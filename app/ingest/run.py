"""Ingest a design package: python -m app.ingest.run [--docs]. Idempotent per design version."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

import yaml
from sqlalchemy import delete, select, update

from app.core import graph as kg
from app.core.db import DATA_DIR, DESIGN_SOURCE, init_db, session
from app.core.models import (Block, Check, Component, DesignVersion, Finding, Net, Pin, Sheet, ToolRun)
from app.ingest import validate as val
from app.ingest.blocks import build_blocks, is_rail
from app.ingest.model import build_model

SEED = os.path.join(os.path.dirname(os.path.dirname(__file__)), "seed", "known_findings.yaml")
KEY_FILES = ["hw/mainboard/mainboard.net", "hw/v2/mainboard.kicad_pcb", "hw/v2/mainboard.kicad_dru",
             "hw/mainboard/partlist.json", "hw/mainboard/netlist.json",
             "docs/schematic-reference/schematic-reference.json", "docs/datasheets/INDEX.csv"]
METHOD = {"Compare with datasheet": "datasheet", "Re-calculate": "calc",
          "Reviewer to decide": "HUMAN-REVIEW", "Measure on prototype": "HUMAN-REVIEW"}
BLOCKED_CHECKS = {"CM5-12": "impedance needs the fab stackup (data/stackup.yaml)"}


def version_id(root):
    h = hashlib.sha256()
    for f in KEY_FILES + sorted(x for x in os.listdir(os.path.join(root, "hw/mainboard")) if x.endswith(".kicad_sch")):
        p = os.path.join(root, f if "/" in f else f"hw/mainboard/{f}")
        h.update(f.encode() + val.md5(p).encode())
    return h.hexdigest()[:16]


def git_hash():
    if os.environ.get("DESIGN_GIT_HASH"):  # set by scripts/design-refresh.sh: the container has no git checkout
        return os.environ["DESIGN_GIT_HASH"]
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=DESIGN_SOURCE, capture_output=True, text=True).stdout.strip() or None
    except OSError:
        return None


def load_json(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8") as f:
        return json.load(f)


def ingest(src=DESIGN_SOURCE, with_docs=False):
    vid = version_id(src)
    dst = os.path.join(DATA_DIR, "design", vid)
    if not os.path.exists(dst):  # all state lives in ./data: keep an immutable copy per version
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.kicad_prl", "__MACOSX"))
    ref = load_json(dst, "docs/schematic-reference/schematic-reference.json")
    partlist = {p["ref"]: p for p in load_json(dst, "hw/mainboard/partlist.json")}
    findings, facts = val.validate(dst, ref, partlist, load_json(dst, "hw/mainboard/netlist.json"))
    model = build_model(dst)  # the KiCad sources are the truth; the reference JSON only enriches
    blocks, part_block = build_blocks(ref, model)

    started = datetime.now(timezone.utc)
    with session() as s:
        for t in (Pin, Component, Net, Sheet, Block):
            s.execute(delete(t).where(t.version_id == vid))
        s.execute(update(DesignVersion).values(active=False))
        dv = s.get(DesignVersion, vid) or DesignVersion(id=vid)
        b = ref["board"]
        dv.source_md5, dv.counts, dv.active, dv.git_hash = facts["md5"], facts["counts"], True, git_hash()
        dv.board = {"outline_mm": b["outline_mm"], "layers": b["layers"], "thickness_mm": b["thickness_mm"],
                    "has_stackup": facts["has_stackup"], "title": ref["meta"]["title"], "status": ref["meta"]["status"],
                    "open_links": b["open_links"]}
        s.merge(dv)
        s.flush()

        sheet_block = {sh: blk["key"] for blk in blocks for sh in blk["sheets"]}
        for sh in ref["sheets"]:
            stem = sh["file"].removesuffix(".kicad_sch")
            s.add(Sheet(version_id=vid, number=sh["number"], name=sh["name"], file=sh["file"], block_key=sheet_block.get(stem)))

        comps, pins = [], []
        for r, p in model.parts.items():
            rp = ref["parts"].get(r, {})
            fp = model.footprints.get(r)
            comps.append({"ref": r, "block_key": part_block.get(r)})
            s.add(Component(version_id=vid, ref=r, value=p["value"], footprint=p["footprint"], sheet=p["sheet"],
                            block_key=part_block.get(r), mpn=p["fields"].get("MPN") or rp.get("mpn") or None,
                            manufacturer=rp.get("manufacturer") or None, lcsc=p["fields"].get("LCSC") or None,
                            description=rp.get("description"), role=rp.get("role"), sourcing=rp.get("sourcing"),
                            on_pcb=fp is not None,
                            pcb=fp and {"x": fp["x"], "y": fp["y"], "rotation_deg": fp["rot"], "side": fp["side"]}))
        for p in model.pins:
            pad = model.pads.get(f"{p['ref']}.{p['pin']}") or {}
            pins.append({**p, "x": pad.get("x"), "y": pad.get("y")})
        for r in sorted(set(model.footprints) - set(model.parts)):  # H1-H8: on the board, not in the schematic
            s.add(Component(version_id=vid, ref=r, value=model.footprints[r]["value"] or "", footprint=model.footprints[r]["footprint"],
                            sheet="", on_pcb=True))
        s.add_all(Pin(version_id=vid, **p) for p in pins)

        nets = []
        for name, n in model.nets.items():
            rn = ref["nets"].get(name, {})
            rail = is_rail(name, n["cls"])
            nets.append({"name": name, "is_rail": rail})
            s.add(Net(version_id=vid, name=name, cls=n["cls"], is_rail=rail, pin_count=len(n["nodes"]),
                      extra={k: rn.get(k) for k in ("current_rule", "differential_pair", "mcu", "supply_net")}))
        for blk in blocks:
            s.add(Block(version_id=vid, **blk))

        block_of_check = {cid: blk["key"] for blk in blocks for cid in blk["check_ids"]}
        for c in ref["checks"]:
            s.merge(Check(id=c["id"], chapter=c["chapter"], type=c["type"], text=c["text"],
                          block_key=block_of_check.get(c["id"]), method=METHOD.get(c["type"], "HUMAN-REVIEW"),
                          status="BLOCKED" if c["id"] in BLOCKED_CHECKS else "NEEDS-REVIEW"))

        # ingest findings keep their first-seen time across re-ingests; ones that no longer occur are removed
        prior = {f.id: f for f in s.scalars(select(Finding).where(Finding.source == "ingest", Finding.version_id == vid))}
        seen, keep = {}, set()
        for f in findings:
            seen[f["id"]] = seen.get(f["id"], 0) + 1
            fid = f"{f['id']}-{seen[f['id']]}"[:32]
            keep.add(fid)
            ev = [{"label": "TOOL-VERIFIED", "tool": "ingest", "excerpt": (json.dumps(f["detail"]) if f["detail"] else f["title"])[:300]}]
            s.merge(Finding(id=fid, version_id=vid, source="ingest", title=f["title"], severity=f["severity"],
                            verdict="INFO" if f["severity"] == "info" else "FAIL", evidence=ev,
                            status=prior[fid].status if fid in prior else "OPEN",
                            **({"created_at": prior[fid].created_at} if fid in prior else {})))
        for fid in set(prior) - keep:
            s.delete(prior[fid])
        with open(SEED, encoding="utf-8") as fh:
            for k in yaml.safe_load(fh):
                old = s.get(Finding, k["id"])
                s.merge(Finding(id=k["id"], version_id=vid, source="preloaded", check_id=k.get("check_id"), title=k["title"],
                                severity=k["severity"], verdict=k["verdict"], status=old.status if old else "OPEN",
                                evidence=k.get("evidence", []), refs=k.get("refs", []), nets=k.get("nets", []),
                                scope=k.get("scope", "parts"), locations=k.get("locations", []), note=k.get("note")))

        g = kg.build(comps, pins, nets, blocks)
        kg.persist(s, vid, g)

        run_id = f"ingest-{started:%Y%m%d-%H%M%S}"
        s.add(ToolRun(id=run_id, kind="ingest", version_id=vid, tool_version="app.ingest", args=[src], status="done",
                      summary={"counts": facts["counts"], "findings": len(findings),
                               "high": sum(f["severity"] == "high" for f in findings)},
                      started_at=started, finished_at=datetime.now(timezone.utc)))
    if with_docs:
        from app.ingest import docs
        docs.ingest_docs(dst)
    return vid, findings, facts


if __name__ == "__main__":
    init_db()
    vid, findings, facts = ingest(with_docs="--docs" in sys.argv)
    print(json.dumps({"version": vid, "counts": facts["counts"],
                      "findings": [(f["id"], f["severity"], f["title"]) for f in findings]}, indent=1))
