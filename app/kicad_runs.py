"""ERC/DRC via kicad-cli with every check enabled, on a temporary side-by-side copy (project files untouched)."""
import collections
import json
import os
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.db import DATA_DIR, session
from app.core.models import DesignVersion, ToolRun

# Checks KiCad ignores by default or the project sets to "ignore" (Phase 0 §3, §4); all are forced to "warning".
ERC_FORCE = ["single_global_label", "four_way_junction", "simulation_model_issue", "footprint_filter"]


def new_run_id(kind):
    return f"{kind}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"


def kicad_version():
    return subprocess.run(["kicad-cli", "version"], capture_output=True, text=True).stdout.strip()


def side_by_side(design, tmp):
    """Schematic project + board in one folder (needed for parity), with every rule severity on."""
    shutil.copytree(os.path.join(design, "hw/mainboard"), tmp, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.kicad_prl"))
    for ext in ("kicad_pcb", "kicad_dru", "kicad_pro"):
        shutil.copy(os.path.join(design, f"hw/v2/mainboard.{ext}"), tmp)
    p = os.path.join(tmp, "mainboard.kicad_pro")
    with open(p) as f:
        pro = json.load(f)
    erc = pro.setdefault("erc", {}).setdefault("rule_severities", {})
    for k in ERC_FORCE:
        erc[k] = "warning"
    for k, v in list(erc.items()):
        if v == "ignore":
            erc[k] = "warning"
    drc = pro["board"]["design_settings"]["rule_severities"]
    for k, v in list(drc.items()):
        if v == "ignore":
            drc[k] = "warning"
    with open(p, "w") as f:
        json.dump(pro, f, indent=2)


def summarize(kind, rep):
    if kind == "erc":
        vs = [v for s in rep["sheets"] for v in s["violations"]]
        groups = {"violations": vs}
    else:
        groups = {"violations": rep["violations"], "unconnected": rep["unconnected_items"],
                  "parity": rep["schematic_parity"]}
    out = {"ignored_checks": [c["key"] for c in rep.get("ignored_checks", [])]}
    for g, vs in groups.items():
        by = collections.defaultdict(list)
        for v in vs:
            by[v["type"]].append(v)
        out[g] = {"total": len(vs), "by_type": {
            t: {"count": len(l), "severity": l[0]["severity"], "description": l[0]["description"],
                "examples": ["; ".join(i["description"] for i in v["items"])[:160] for v in l[:3]],
                # kicad-cli stops at 199 reports per type: treat as a lower bound
                "capped": len(l) == 199}
            for t, l in sorted(by.items(), key=lambda x: -len(x[1]))}}
    return out


def run(kind, user="system"):
    assert kind in ("erc", "drc")
    with session() as s:
        dv = s.scalar(select(DesignVersion).where(DesignVersion.active))
        if dv is None:
            raise RuntimeError("no design ingested")
        vid = dv.id
        rid = new_run_id(kind)
        s.add(ToolRun(id=rid, kind=kind, version_id=vid, tool_version=f"kicad-cli {kicad_version()}", args=[],
                      status="running", user=user, started_at=datetime.now(timezone.utc)))
    out_dir = os.path.join(DATA_DIR, "runs", rid)
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{kind}.json")
    with tempfile.TemporaryDirectory() as tmp:
        side_by_side(os.path.join(DATA_DIR, "design", vid), tmp)
        if kind == "erc":
            args = ["kicad-cli", "sch", "erc", "--format", "json", "--severity-all", "-o", out,
                    os.path.join(tmp, "mainboard.kicad_sch")]
        else:
            args = ["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "-o", out,
                    os.path.join(tmp, "mainboard.kicad_pcb")]
        p = subprocess.run(args, capture_output=True, text=True)
    with session() as s:
        r = s.get(ToolRun, rid)
        r.args = [a.replace(tmp, "<tmp>") for a in args]
        r.finished_at = datetime.now(timezone.utc)
        if not os.path.exists(out):
            r.status, r.summary = "error", {"stderr": p.stderr[-2000:], "exit": p.returncode}
        else:
            with open(out) as f:
                r.summary = summarize(kind, json.load(f))
            r.status, r.raw_path = "done", os.path.relpath(out, DATA_DIR)
    return rid
