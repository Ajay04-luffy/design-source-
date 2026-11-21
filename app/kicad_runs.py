"""ERC/DRC via kicad-cli with every check enabled, on a temporary side-by-side copy (project files untouched)."""
import collections
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.db import DATA_DIR, session
from app.core.models import DesignVersion, Net, ToolRun

# Checks KiCad ignores by default or the project sets to "ignore" (Phase 0 §3, §4); all are forced to "warning".
ERC_FORCE = ["single_global_label", "four_way_junction", "simulation_model_issue", "footprint_filter"]


def new_run_id(kind):
    return f"{kind}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"


def kicad_version():
    return subprocess.run(["kicad-cli", "version"], capture_output=True, text=True).stdout.strip()


def side_by_side(design, tmp, all_checks=True):
    """Schematic project + board in one folder (needed for parity); all_checks forces every rule severity on."""
    shutil.copytree(os.path.join(design, "hw/mainboard"), tmp, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.kicad_prl"))
    for ext in ("kicad_pcb", "kicad_dru", "kicad_pro"):
        shutil.copy(os.path.join(design, f"hw/v2/mainboard.{ext}"), tmp)
    if not all_checks:
        return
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


BRACKET = re.compile(r"\[([^\]]+)\]")
REF_IN = re.compile(r"(?:Footprint|Symbol) (\S+)")


def classify(group, v, ctx):
    """(benign, reason) for one ERC/DRC item, per the Phase 0 classification (design-overview.md §3a/§4a).
    Item-level where the data allows; anything not known to be benign needs attention."""
    t, d = v["type"], v["items"][0]["description"] if v["items"] else ""
    if group == "unconnected":
        return False, "open link (layout unfinished; KO-01)"
    if t == "single_global_label":
        name = (re.search(r"'(.*)'", d) or [None, ""])[1]
        n = ctx["pins"].get(name, 0)
        return (n >= 2, f"label's net joins {n} pins" if n >= 2 else f"label's net has only {n} pin(s)")
    if t in ("track_dangling", "via_dangling"):
        return True, "leftover routing stub (Phase 0: clean-up, not an error)"
    if t.startswith("silk_") or t in ("footprint_filter", "footprint_filters_mismatch", "footprint_symbol_field_mismatch"):
        return True, "cosmetic (silkscreen / library filter / missing Note field)"
    if t == "track_not_centered_on_via":
        net = (BRACKET.search(d) or [None, ""])[1]
        hc = "HighCurrent" in (ctx["cls"].get(net) or "")
        return (not hc, f"net {net} is HighCurrent: check the via joint" if hc else "off-centre on a non-high-current net")
    if t == "net_conflict":
        ok = "given by schematic (unconnected-" in v["description"]
        return ok, "pad is a schematic no-connect" if ok else "pad net differs from the schematic"
    if t == "extra_footprint":
        ref = (REF_IN.search(d) or [None, ""])[1]
        ok = bool(re.fullmatch(r"H[1-8]", ref))
        return ok, "mounting hole, board-only by design" if ok else f"{ref} is on the board but not in the schematic"
    if t == "footprint_symbol_mismatch":
        ref = (REF_IN.search(d) or [None, ""])[1]
        ok = ref.startswith("TP") and "bill of materials" in v["description"]
        return ok, "test point BOM flag" if ok else "footprint attributes differ from the symbol"
    return False, {"lib_symbol_mismatch": "embedded symbol differs from the library: check pin numbers",
                   "lib_footprint_mismatch": "footprint differs from its library copy",
                   "footprint_type_mismatch": "footprint attribute vs pads (may drop the part from the CPL)"}.get(t, "not classified as benign")


def summarize(kind, rep, ctx=None):
    ctx = ctx or {"pins": {}, "cls": {}}
    if kind == "erc":
        groups = {"violations": [v for s in rep["sheets"] for v in s["violations"]]}
    else:
        groups = {"violations": rep["violations"], "unconnected": rep["unconnected_items"],
                  "parity": rep["schematic_parity"]}
    out = {"ignored_checks": [c["key"] for c in rep.get("ignored_checks", [])], "needs_attention": 0, "total": 0}
    for g, vs in groups.items():
        by = collections.defaultdict(list)
        for v in vs:
            by[v["type"]].append((v, *classify(g, v, ctx)))
        types = {}
        for t, rows in sorted(by.items(), key=lambda x: -len(x[1])):
            bad = [r for r in rows if not r[1]]
            show = bad or rows  # examples: the items that need attention first
            types[t] = {"count": len(rows), "benign": len(rows) - len(bad), "attention": len(bad),
                        "severity": rows[0][0]["severity"], "description": rows[0][0]["description"],
                        "reason": (bad or rows)[0][2],
                        "examples": ["; ".join(i["description"] for i in r[0]["items"])[:160] for r in show[:3]],
                        # kicad-cli stops at 199 reports per type: treat as a lower bound
                        "capped": len(rows) == 199}
        att = sum(x["attention"] for x in types.values())
        out[g] = {"total": len(vs), "needs_attention": att, "benign": len(vs) - att, "by_type": types}
        out["needs_attention"] += att
        out["total"] += len(vs)
    return out


def context(s, vid):
    nets = s.scalars(select(Net).where(Net.version_id == vid)).all()
    return {"pins": {n.name: n.pin_count for n in nets}, "cls": {n.name: n.cls for n in nets}}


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
    with session() as s:
        ctx = context(s, vid)
    out_dir = os.path.join(DATA_DIR, "runs", rid)
    os.makedirs(out_dir, exist_ok=True)
    summary, errors, all_args = {}, {}, []
    for variant in ("project", "all_checks"):  # the project's own rule settings, then every check forced on
        out = os.path.join(out_dir, f"{kind}-{variant}.json")
        with tempfile.TemporaryDirectory() as tmp:
            side_by_side(os.path.join(DATA_DIR, "design", vid), tmp, all_checks=variant == "all_checks")
            if kind == "erc":
                args = ["kicad-cli", "sch", "erc", "--format", "json", "--severity-all", "-o", out,
                        os.path.join(tmp, "mainboard.kicad_sch")]
            else:
                args = ["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "-o", out,
                        os.path.join(tmp, "mainboard.kicad_pcb")]
            p = subprocess.run(args, capture_output=True, text=True)
            all_args.append([a.replace(tmp, "<tmp>") for a in args])
        if os.path.exists(out):
            with open(out) as f:
                summary[variant] = summarize(kind, json.load(f), ctx)
        else:
            errors[variant] = {"stderr": p.stderr[-2000:], "exit": p.returncode}
    with session() as s:
        r = s.get(ToolRun, rid)
        r.args = all_args
        r.finished_at = datetime.now(timezone.utc)
        if errors:
            r.status, r.summary = "error", {"errors": errors, **summary}
        else:
            # headline = the all-checks run's items that need attention (project run shown alongside)
            r.status = "done"
            r.summary = {**summary, "needs_attention": summary["all_checks"]["needs_attention"],
                         "total": summary["all_checks"]["total"]}
            r.raw_path = os.path.relpath(out_dir, DATA_DIR)
    return rid
