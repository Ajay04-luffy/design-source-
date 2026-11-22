"""Reports: Jinja2 HTML rendered to PDF with WeasyPrint, stored under DATA_DIR/reports/<id>/ and listed in `report`.
Kinds: verify (one per verification run, automatic), board (whole-board review with the PASS spot-check list),
check (one check), block (one functional block). Content comes from the latest verify / ERC / DRC runs."""
import glob
import hashlib
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select

from app.core.db import DATA_DIR
from app.core.models import Block, Check, Finding, Report, RuleResult, ToolRun
from app.kicad_runs import kicad_version
from app.rules import engine
from app.services import active_version, finding_evidence, latest_run, run_view

ENV = Environment(loader=FileSystemLoader(os.path.join(os.path.dirname(__file__), "templates")), autoescape=select_autoescape())
KINDS = ("verify", "board", "check", "block")


def ev_text(e):
    """One evidence line as the report prints it: label, run id or file p. N (match), excerpt."""
    if e["label"] == "TOOL-VERIFIED":
        where = f"{e.get('tool')} run {e.get('run_id')}"
    else:
        where = e.get("file", "") + (f" p. {e['page']}" if e.get("page") else f" ({e['section']})" if e.get("section") else "")
        where += f", {e['match']} match" if e.get("match") else ""
    return {"label": e["label"], "where": where, "excerpt": e.get("excerpt")}


def snapshot(vid, out_dir, points):
    """Board courtyards + edge (kicad-cli SVG, board mm coordinates) with numbered markers; None if nothing located."""
    if not points:
        return None
    svg = os.path.join(out_dir, "board.svg")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["kicad-cli", "pcb", "export", "svg", "--layers", "Edge.Cuts,F.CrtYd,B.CrtYd", "--mode-single",
                        "--page-size-mode", "2", "--exclude-drawing-sheet", "--drill-shape-opt", "0", "-o", svg,
                        os.path.join(DATA_DIR, "design", vid, "hw/v2/mainboard.kicad_pcb")], capture_output=True, cwd=tmp)
    if not os.path.exists(svg):
        return None
    marks = "".join(f'<circle cx="{p["x"]}" cy="{p["y"]}" r="2.2" fill="none" stroke="#dc2626" stroke-width="0.7"/>'
                    f'<text x="{p["x"] + 2.6}" y="{p["y"] - 1.6}" font-size="4" fill="#dc2626" font-family="sans-serif">{p["n"]}</text>'
                    for p in points)
    with open(svg, encoding="utf-8") as f:
        text = f.read()
    with open(svg, "w", encoding="utf-8") as f:
        f.write(text.replace("</svg>", marks + "</svg>"))
    return svg


def model_inputs(vid):
    """The KiCad files the rule model is built from (app.ingest.model.build_model), with md5."""
    root = os.path.join(DATA_DIR, "design", vid)
    files = sorted(glob.glob(os.path.join(root, "hw/mainboard/*.kicad_sch"))) + [os.path.join(root, "hw/v2/mainboard.kicad_pcb")]
    return [{"path": os.path.relpath(f, root), "md5": hashlib.md5(open(f, "rb").read()).hexdigest()} for f in files if os.path.exists(f)]


def simulations(s, check_ids, out_dir):
    """Latest judged simulation of each name touching these checks, with models, validation runs and a waveform plot."""
    import json as _json
    runs = s.scalars(select(ToolRun).where(ToolRun.kind == "sim", ToolRun.status == "done").order_by(ToolRun.finished_at.desc())).all()
    seen, out = set(), []
    for r in runs:
        sm = r.summary or {}
        name = sm.get("name")
        if not name or name in seen or not sm.get("criteria") or (r.user or "").startswith("test-") or not set(sm.get("check_ids", [])) & set(check_ids):
            continue
        seen.add(name)
        plot = None
        vec = os.path.join(DATA_DIR, sm["vectors"], "vectors.json") if sm.get("vectors") else None
        if vec and os.path.exists(vec):
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            with open(vec) as f:
                v = _json.load(f)
            fig, ax = plt.subplots(figsize=(7, 2.6), dpi=120)
            for label, ys in v["series"].items():
                ax.plot(v["x"], ys, label=label, linewidth=1)
            ax.legend(fontsize=7)
            ax.tick_params(labelsize=7)
            fig.tight_layout()
            plot = f"sim_{len(out)}.png"
            fig.savefig(os.path.join(out_dir, plot))
            plt.close(fig)
        out.append({"run": r.id, "name": name, "checks": sm.get("check_ids", []), "plot": plot,
                    "criteria": [{"status": c["status"], "message": c["message"], "estimates": c.get("estimates", [])} for c in sm["criteria"]],
                    "models": sm.get("models", []), "how": sm.get("how")})
    return out


def gather(s, kind, scope):
    v = active_version(s)
    ver = s.get(ToolRun, scope) if kind == "verify" and scope else latest_run(s, "verify")
    erc, drc = latest_run(s, "erc"), latest_run(s, "drc")
    results = s.scalars(select(RuleResult).where(RuleResult.run_id == ver.id).order_by(RuleResult.rule_id, RuleResult.id)).all() if ver else []
    checks = s.scalars(select(Check).order_by(Check.id)).all()
    findings = [f for f in s.scalars(select(Finding).where(Finding.status.notin_(["SUPERSEDED", "FIXED"])).order_by(Finding.id))
                if f.severity != "info"]
    title = {"verify": f"Verification run {ver.id if ver else '-'}", "board": "Whole-board review"}.get(kind)
    if kind == "check":
        c = s.get(Check, scope)
        if c is None:
            raise ValueError(f"no check {scope!r}")
        checks, results = [c], [r for r in results if c.id in r.check_ids]
        findings = [f for f in findings if f.check_id == c.id]
        title = f"Check {c.id}"
    elif kind == "block":
        b = s.scalar(select(Block).where(Block.version_id == v.id, Block.key == scope))
        if b is None:
            raise ValueError(f"no block {scope!r}")
        refs, cids = set(b.refs), set(b.check_ids)
        checks = [c for c in checks if c.id in cids]
        results = [r for r in results if set(r.refs) & refs or set(r.check_ids) & cids]
        findings = [f for f in findings if set(f.refs or []) & refs or f.check_id in cids]
        title = f"Block {b.no}: {b.title}"
    cmap = engine.load_checks_map()
    rules = {r.id: r for r in engine.load_rules()}
    rows = [{"id": r.id, "rule": r.rule_id, "status": r.status, "message": r.message, "checks": r.check_ids, "margin": r.margin,
             "estimates": r.estimates, "fix": r.fix, "evidence": [ev_text(e) for e in r.evidence],
             "conditions": (r.detail or {}).get("conditions", [])} for r in results]
    from app.verify import check_status
    cov = (ver.summary or {}).get("coverage", {}) if ver else {}
    points, located = [], []
    for f in findings:
        for p in (f.locations or [])[:40]:
            points.append({"x": p["x"], "y": p["y"], "n": len(located) + 1})
        if f.locations:
            located.append({"n": len(located) + 1, "id": f.id, "title": f.title, "count": len(f.locations)})
    return {
        "title": title, "kind": kind, "scope": scope, "version": v, "erc": run_view(erc), "drc": run_view(drc),
        "ver": ver, "kicad": kicad_version(), "model_inputs": model_inputs(v.id),
        "counts": {st: sum(1 for r in rows if r["status"] == st) for st in engine.STATUSES},
        "checks": [{"id": c.id, "type": c.type, "status": c.status, "text": c.text,
                    "coverage": cov.get(c.id) or check_status(c.id, cmap.get(c.id, {}) if cmap.get(c.id, {}).get("method") == "rules" else {}, [], c.text)[1],
                    "method": cmap.get(c.id, {}).get("method", "human"), "rules": cmap.get(c.id, {}).get("rules", [])} for c in checks],
        "rules": [{"id": r.id, "method": r.method, "description": r.description} for r in rules.values()],
        "results": rows, "fails": [r for r in rows if r["status"] == "FAIL"],
        "passes": [r for r in rows if r["status"] == "PASS"] if kind in ("board", "check", "block") else [],
        "assumptions": sorted({e for r in rows for e in r["estimates"]}),
        "findings": [{"id": f.id, "verdict": f.verdict, "severity": f.severity, "status": f.status, "title": f.title, "note": f.note,
                      "evidence": [ev_text(e.model_dump(exclude_none=True)) for e in finding_evidence(s, f)]} for f in findings],
        "points": points, "located": located,
        "run_ids": {"verify": ver and ver.id, "erc": erc and erc.id, "drc": drc and drc.id},
    }


def create(s, kind, scope=None, user="system"):
    import weasyprint
    if kind not in KINDS:
        raise ValueError(f"report kind must be one of {KINDS}")
    ctx = gather(s, kind, scope)
    rid = f"rep-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    out = os.path.join(DATA_DIR, "reports", rid)
    os.makedirs(out, exist_ok=True)
    ctx.update(id=rid, created_by=user, created_at=datetime.now(timezone.utc), snapshot=snapshot(ctx["version"].id, out, ctx["points"]),
               simulations=simulations(s, [c["id"] for c in ctx["checks"]], out))
    html = ENV.get_template("report.html").render(**ctx)
    with open(os.path.join(out, "report.html"), "w", encoding="utf-8") as f:
        f.write(html)
    weasyprint.HTML(string=html, base_url=out).write_pdf(os.path.join(out, "report.pdf"))
    s.add(Report(id=rid, kind=kind, scope=scope or (ctx["ver"].id if kind == "verify" and ctx["ver"] else None),
                 version_id=ctx["version"].id, git_hash=ctx["version"].git_hash, run_ids=ctx["run_ids"], created_by=user,
                 summary={"title": ctx["title"], "counts": ctx["counts"], "checks": len(ctx["checks"]), "findings": len(ctx["findings"]),
                          "passes": len(ctx["passes"])}))
    s.flush()
    return rid


def path(rid, fmt):
    p = os.path.join(DATA_DIR, "reports", os.path.basename(rid), f"report.{fmt}")
    return p if fmt in ("pdf", "html") and os.path.exists(p) else None
