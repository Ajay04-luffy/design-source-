"""REST API for the web UI. Everything except /health and /api/login needs a logged-in session."""
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from starlette.middleware.sessions import SessionMiddleware

from app import auth, services
from app.core.db import DATA_DIR, SessionLocal, init_db
from app.core.evidence import cap
from app.core.models import (AuditLog, Block, Check, CheckResult, Component, Finding, Net, Pin, Report, ReviewAction,
                             ToolRun)
from app.worker import enqueue_once

DOCS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "docs")
LOOKUP_TOOLS = ("design_overview", "get_block", "get_component", "get_net", "trace_path", "search_docs", "list_checks",
                "list_findings", "get_run", "get_report")


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="PCB review", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
_secret = os.environ.get("SESSION_SECRET", "")
if len(_secret) < 32:
    raise RuntimeError("SESSION_SECRET must be set (32+ random characters) in .env")
PUBLIC_API = {"/api/login", "/api/health", "/api/logout"}


@app.middleware("http")
async def require_session(request: Request, call_next):
    """Without a login session every /api path is 401, existing or not (no route probing); only login and health are public."""
    if request.url.path.startswith("/api") and request.url.path not in PUBLIC_API and not request.session.get("user"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    return await call_next(request)


# added after the gate so it runs first (Starlette runs the last-added middleware outermost) and fills request.session
app.add_middleware(SessionMiddleware, secret_key=_secret, session_cookie="pcbr_session", max_age=12 * 3600,
                   same_site="lax", https_only=os.environ.get("PUBLIC_BASE_URL", "").startswith("https://"))


def db():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def user(request: Request):
    name = request.session.get("user")
    if not name:
        raise HTTPException(401, "login required")
    return name


@app.exception_handler(services.NotFound)
async def not_found(_req, e):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.get("/health")
@app.get("/api/health")
def health():
    return {"ok": True}


# ---------------------------------------------------------------- session

class Login(BaseModel):
    name: str
    password: str


@app.post("/api/login")
def login(body: Login, request: Request, s=Depends(db)):
    ip = auth.client_ip({k.lower(): v for k, v in request.headers.items()}, request.client and request.client.host)
    if auth.is_blocked(s, ip, "web"):
        auth.record_failure(s, ip, "web", f"blocked attempt for {body.name[:40]}", blocked=True)
        mins = auth.retry_after_minutes(s, ip, "web")
        s.commit()
        raise HTTPException(429, f"too many attempts, try again in {mins} minutes", headers={"retry-after": str(60 * mins)})
    if not auth.check_password(s, body.name, body.password):
        auth.record_failure(s, ip, "web", f"bad login for {body.name[:40]}")
        s.commit()
        raise HTTPException(401, "wrong name or password")
    request.session.clear()
    request.session["user"] = body.name
    return {"user": body.name}


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(u=Depends(user), s=Depends(db)):
    return {"user": u, "role": auth.roles(s).get(u)}


# ---------------------------------------------------------------- design data

@app.get("/api/overview")
def overview(u=Depends(user), s=Depends(db)):
    return services.design_overview(s)


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def block_pill(checks, findings):
    """Pills count findings when any fail (board-level findings excluded), otherwise checks; always with units."""
    st = [c.status for c in checks]
    fails = sum(f.verdict == "FAIL" and f.status == "OPEN" for f in findings)
    if fails:
        return f"{plural(fails, 'failing finding')}"
    if "BLOCKED" in st:
        return f"{st.count('BLOCKED')} of {plural(len(st), 'check')} blocked"
    if st and all(x == "PASS" for x in st):
        return f"{len(st)} / {len(st)} checks pass"
    return f"{plural(st.count('NEEDS-REVIEW'), 'check')} to review"


@app.get("/api/blocks")
def blocks(u=Depends(user), s=Depends(db)):
    v = services.active_version(s)
    out = []
    for b in s.scalars(select(Block).where(Block.version_id == v.id).order_by(Block.no)):
        checks = s.scalars(select(Check).where(Check.id.in_(b.check_ids))).all()
        fs = services.findings_touching(s, refs=b.refs, include_board=False)  # KO-01 etc. are shown once, board-wide
        lay = [f for f in services.findings_touching(s, refs=b.refs, nets=b.rails) if services.is_layout(f) and f.scope != "board"]
        out.append({"key": b.key, "no": b.no, "title": b.title, "type": b.generic_type, "parts": len(b.refs),
                    "rails": b.rails, "checks": len(checks),
                    "status": {k: sum(c.status == k for c in checks) for k in ("PASS", "FAIL", "NEEDS-REVIEW", "BLOCKED")},
                    "open_findings": sum(f.status == "OPEN" for f in fs), "pill": block_pill(checks, fs),
                    "layout": [{"id": f.id, "title": f.title, "status": f.status} for f in lay]})
    return out


@app.get("/api/checks")
def checks(block: str | None = None, status: str | None = None, u=Depends(user), s=Depends(db)):
    return services.list_checks(s, block=block, status=status, page_size=200)


@app.get("/api/checks/{check_id}")
def check(check_id: str, u=Depends(user), s=Depends(db)):
    env = services.get_check(s, check_id, user=u, via="web", record=False)
    env.data["sims"] = [{"id": x["id"], "name": x["name"], "verdict": x["verdict"]} for x in scenario_rows(s, check=env.data["id"])]
    return env


@app.post("/api/checks/{check_id}/run")
def run_check(check_id: str, u=Depends(user), s=Depends(db)):
    """Phase 1: gathers the check's evidence and records the result in the feed (rules arrive in Phase 2)."""
    return services.get_check(s, check_id, user=u, via="web", record=True)


@app.get("/api/parts/{ref}")
def part(ref: str, u=Depends(user), s=Depends(db)):
    return services.get_component(s, ref)


@app.get("/api/nets/{name:path}")
def net(name: str, page: int = 1, u=Depends(user), s=Depends(db)):
    return services.get_net(s, name, page=page)


@app.get("/api/search")
def search(q: str, u=Depends(user), s=Depends(db)):
    v = services.active_version(s)
    q = q.strip()
    if len(q) < 2:
        return {"parts": [], "nets": [], "checks": []}
    like = f"%{q}%"
    parts = s.scalars(select(Component).where(Component.version_id == v.id, or_(
        Component.ref.ilike(q), Component.value.ilike(like), Component.mpn.ilike(like))).order_by(
        func.length(Component.ref), Component.ref).limit(15)).all()
    nets = s.scalars(select(Net).where(Net.version_id == v.id, Net.name.ilike(like)).order_by(func.length(Net.name)).limit(15)).all()
    cks = s.scalars(select(Check).where(or_(Check.id.ilike(like), Check.text.ilike(like))).order_by(Check.id).limit(15)).all()
    return {"parts": [{"ref": c.ref, "value": c.value, "block": c.block_key} for c in parts],
            "nets": [{"name": n.name, "pins": n.pin_count, "rail": n.is_rail} for n in nets],
            "checks": [{"id": c.id, "status": c.status, "text": cap(c.text, 100)} for c in cks]}


@app.get("/api/locate")
def locate(refs: str = "", nets: str = "", finding: str = "", u=Depends(user), s=Depends(db)):
    """Where to show things in the viewer: each ref's schematic sheet, board pad positions for the nets,
    and a finding's own board locations (e.g. KO-16's vias)."""
    v = services.active_version(s)
    rl = [r for r in refs.split(",") if r][:40]
    nl = [n for n in nets.split(",") if n][:10]
    f = s.get(Finding, finding) if finding else None
    if f and not f.locations and not rl and not nl:  # a bare finding link: show the finding's own parts and nets
        rl, nl = (f.refs or [])[:40], (f.nets or [])[:10]
    comps = s.scalars(select(Component).where(Component.version_id == v.id, Component.ref.in_(rl))).all()
    pads = s.execute(select(Pin.net, Pin.ref, Pin.pin, Pin.x, Pin.y).where(
        Pin.version_id == v.id, Pin.net.in_(nl), Pin.x.is_not(None))).all()
    return {"refs": [{"ref": c.ref, "sheet": f"{c.sheet}.kicad_sch" if c.sheet else None, "pcb": c.pcb} for c in comps],
            "pads": [{"net": n, "ref": r, "pin": p, "x": x, "y": y} for n, r, p, x, y in pads[:2000]],
            "points": (f.locations or []) if f else []}


@app.get("/api/sheets")
def sheets(u=Depends(user), s=Depends(db)):
    """Root sheet first, then the others: the order KiCanvas needs its sources in."""
    v = services.active_version(s)
    files = sorted(os.listdir(os.path.join(DATA_DIR, "design", v.id, "hw/mainboard")))
    sch = [f for f in files if f.endswith(".kicad_sch")]
    return {"version": v.id, "schematic": ["mainboard.kicad_sch"] + [f for f in sch if f != "mainboard.kicad_sch"],
            "board": "mainboard.kicad_pcb"}


@app.get("/api/files/{kind}/{name}")
def design_file(kind: str, name: str, u=Depends(user), s=Depends(db)):
    """KiCad sources for the viewer only (schematic sheets and the board). Datasheets are never served."""
    v = services.active_version(s)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(kicad_sch|kicad_pcb)", name) or kind not in ("sch", "pcb"):
        raise HTTPException(404)
    folder = "hw/mainboard" if kind == "sch" else "hw/v2"
    path = os.path.join(DATA_DIR, "design", v.id, folder, name)
    if not os.path.isfile(path):
        raise HTTPException(404)
    return FileResponse(path, media_type="text/plain", headers={"cache-control": "private, max-age=3600"})


@app.get("/api/help/connector", response_class=PlainTextResponse)
def connector_help(u=Depends(user)):
    with open(os.path.join(DOCS_DIR, "CONNECTOR-SETUP.md"), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- findings feed

def reviews_for(s, targets):
    out, role_of = {}, auth.roles(s)
    for r in s.scalars(select(ReviewAction).where(ReviewAction.target.in_(targets)).order_by(ReviewAction.at)):
        out.setdefault(r.target, []).append({"user": r.user, "role": role_of.get(r.user), "action": r.action, "comment": r.comment, "at": r.at})
    return out


@app.get("/api/feed")
def feed(lookups: bool = False, limit: int = 100, u=Depends(user), s=Depends(db)):
    items = []
    for f in s.scalars(select(Finding).where(Finding.status != "SUPERSEDED")):
        items.append({"kind": "note" if f.severity == "info" else "finding", "scope": f.scope,
                      "target": f"finding:{f.id}", "id": f.id, "verdict": f.verdict, "severity": f.severity,
                      "status": f.status, "check_id": f.check_id, "title": f.title, "note": f.note, "source": f.source,
                      "group": "rule" if f.source == "rule" else None,  # shown collapsed under the verify run
                      "evidence": [e.model_dump(exclude_none=True) for e in services.finding_evidence(s, f)],
                      "refs": f.refs, "nets": [] if f.locations else f.nets, "locations": len(f.locations or []),
                      "layout": services.is_layout(f), "change": f.change, "user": None, "at": f.created_at})
    # one item per check (its latest result) and per tool (its latest finished run): re-runs update, never duplicate
    latest_cr, n_cr = {}, {}
    for r in s.scalars(select(CheckResult).order_by(CheckResult.at.desc())):
        if auth.is_test_user(r.user):
            continue
        n_cr[r.check_id] = n_cr.get(r.check_id, 0) + 1
        latest_cr.setdefault(r.check_id, r)
    for r in latest_cr.values():
        items.append({"kind": "check_result", "target": f"check_result:{r.id}", "id": r.check_id, "verdict": r.verdict,
                      "check_id": r.check_id, "title": r.summary, "evidence": r.evidence, "refs": [], "nets": [],
                      "user": r.user, "via": r.via, "at": r.at, "runs": n_cr[r.check_id]})
    for kind in ("erc", "drc", "verify", "refresh"):
        runs = [t for t in s.scalars(select(ToolRun).where(ToolRun.kind == kind).order_by(ToolRun.created_at.desc()))
                if not auth.is_test_user(t.user)]
        done = [t for t in runs if t.status == "done"]
        show = [t for t in runs if t.status in ("queued", "running") and (not done or t.created_at > done[0].created_at)]
        show += done[:1]
        for t in show:
            fin = t.status == "done"
            items.append({"kind": "tool_run", "target": f"tool_run:{t.id}", "id": t.id,
                          "verdict": services.run_verdict(t.summary) if fin else "NEEDS-REVIEW",
                          "title": services.run_line(kind, t) if fin else f"{kind.upper()} {t.status}",
                          "evidence": [{"label": "TOOL-VERIFIED", "tool": kind, "run_id": t.id}] if fin else [],
                          "detail": services.run_view(t) if fin and kind != "verify" else None, "refs": [], "nets": [], "user": t.user,
                          "layout": kind == "drc",
                          "at": t.finished_at or t.created_at, "runs": len(done)})
    if lookups:
        for a in s.scalars(select(AuditLog).where(AuditLog.tool.in_(LOOKUP_TOOLS), ~AuditLog.user.startswith(auth.TEST_PREFIX),
                                                  AuditLog.user != "local").order_by(AuditLog.at.desc()).limit(limit)):
            items.append({"kind": "lookup", "target": None, "id": a.id, "verdict": a.verdict, "title": f"{a.tool}({a.args})",
                          "evidence": [], "refs": [], "nets": [], "user": a.user, "at": a.at})
    items.sort(key=lambda i: i["at"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    items = items[:limit]
    by_check = {}
    for sc in scenario_rows(s):
        for cid in sc["check_ids"]:
            by_check.setdefault(cid, []).append({"id": sc["id"], "name": sc["name"], "verdict": sc["verdict"]})
    for i in items:
        if i.get("check_id") in by_check:
            i["sims"] = by_check[i["check_id"]][:5]
    rv, role_of = reviews_for(s, [i["target"] for i in items if i["target"]]), auth.roles(s)
    for i in items:
        i["role"] = role_of.get(i["user"])
        i["reviews"] = [r for r in rv.get(i["target"], []) if not auth.is_test_user(r["user"])]
    return items


class Review(BaseModel):
    action: str
    comment: str | None = None


@app.post("/api/review/{target}")
def review(target: str, body: Review, u=Depends(user), s=Depends(db)):
    try:
        target, exists = services.review_target(s, target)
    except services.NotFound:
        raise HTTPException(404, f"unknown feed item {target}")
    kind = target.split(":")[0]
    if body.action not in ("accept", "reject", "comment") or (body.action == "comment" and not (body.comment or "").strip()):
        raise HTTPException(422, "action must be accept, reject or comment (comment needs text)")
    if kind == "finding" and exists.severity == "info" and body.action != "comment":
        raise HTTPException(422, "ingest notes are informational: comment only, no accept/reject")
    s.add(ReviewAction(target=target, user=u, action=body.action, comment=(body.comment or "").strip()[:2000] or None))
    if kind == "finding" and body.action in ("accept", "reject"):
        exists.status = "ACCEPTED" if body.action == "accept" else "REJECTED"
    return {"ok": True}


# ---------------------------------------------------------------- reports

@app.get("/api/reports")
def reports(kind: str | None = None, scope: str | None = None, limit: int = 50, u=Depends(user), s=Depends(db)):
    q = select(Report).order_by(Report.created_at.desc()).limit(min(limit, 200))
    if kind:
        q = q.where(Report.kind == kind)
    if scope:
        q = q.where(Report.scope == scope)
    return [{"id": r.id, "kind": r.kind, "scope": r.scope, "title": r.summary.get("title"), "counts": r.summary.get("counts"),
             "created_by": r.created_by, "created_at": r.created_at, "run_ids": r.run_ids} for r in s.scalars(q)]


class NewReport(BaseModel):
    kind: str
    scope: str | None = None


@app.post("/api/reports")
def new_report(body: NewReport, u=Depends(user), s=Depends(db)):
    from app import report
    try:
        return {"id": report.create(s, body.kind, body.scope, user=u)}
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/reports/{rid}/pdf")
def report_pdf(rid: str, u=Depends(user)):
    from app import report
    p = report.path(rid, "pdf")
    if not p:
        raise HTTPException(404, "no such report")
    return FileResponse(p, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{os.path.basename(rid)}.pdf"'})


# ---------------------------------------------------------------- simulations and design targets

class SpecBody(BaseModel):
    spec: dict


class HashBody(BaseModel):
    spec_hash: str


def sim_call(fn, *args):
    try:
        return fn(*args)
    except services.NotFound as e:
        raise HTTPException(422, str(e))


def scenario_rows(s, check=None, block=None):
    """Every scenario with its state, latest run verdict, model kinds and author (newest first)."""
    from app.core.models import Scenario as Row
    from app.sim import service as sim
    checks_in_block = {c.id for c in s.scalars(select(Check).where(Check.block_key == block))} if block else None
    out = []
    for row in s.scalars(select(Row).order_by(Row.created_at.desc())):
        if auth.is_test_user(row.created_by):
            continue
        cids = row.spec.get("check_ids") or []
        if check and check.upper() not in cids:
            continue
        if checks_in_block is not None and not set(cids) & checks_in_block:
            continue
        r = sim.latest_run(s, row.id)
        sm = (r.summary or {}) if r else {}
        out.append({"id": row.id, "name": row.name, "check_ids": cids, "created_by": row.created_by, "created_at": row.created_at,
                    "status": "run" if r and r.status == "done" else row.state, "run_status": r.status if r else None,
                    "verdict": sm.get("verdict") if r and r.status == "done" else None, "run_id": r.id if r else None,
                    "models": [{"id": m["id"], "kind": m["kind"], "validated": m.get("validated")} for m in sm.get("models", [])]
                              or [{"id": v, "kind": "forced", "validated": None} for v in (row.spec.get("models") or {}).values()]})
    return out


@app.get("/api/scenarios")
def scenarios(check: str | None = None, block: str | None = None, u=Depends(user), s=Depends(db)):
    return scenario_rows(s, check, block)


@app.get("/api/sim-templates")
def sim_templates(u=Depends(user)):
    from app.sim import templates
    return templates.listing()


class NewScenario(BaseModel):
    template: str


@app.post("/api/scenarios")
def scenario_new(body: NewScenario, u=Depends(user), s=Depends(db)):
    """A draft from a bench template; the user edits the bindings, then confirms and runs it."""
    from app.ingest.model import build_model
    from app.sim import service as sim
    from app.sim import templates
    try:
        spec = templates.build_spec(build_model(os.path.join(DATA_DIR, "design", services.active_version(s).id)), body.template)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return sim_call(sim.create, s, spec, u).data


@app.get("/api/scenarios/{sid}")
def scenario(sid: int, u=Depends(user), s=Depends(db)):
    """The scenario (for the simulation screen) with its latest run: measurements, criteria, models and waveforms."""
    from app.core.models import Scenario as Row
    from app.sim import service as sim
    row = s.get(Row, sid)
    if row is None:
        raise HTTPException(404, "no such scenario")
    r = sim.latest_run(s, sid)
    run = None
    if r is not None:
        run = {"id": r.id, "status": r.status, "summary": r.summary, "at": r.finished_at or r.created_at}
        vec = os.path.join(DATA_DIR, (r.summary or {}).get("vectors") or "-", "vectors.json")
        if os.path.exists(vec):
            with open(vec) as f:
                run["waveforms"] = json.load(f)
    return {"id": row.id, "name": row.name, "state": row.state, "spec_hash": row.spec_hash, "spec": row.spec,
            "created_by": row.created_by, "confirmed_by": row.confirmed_by, "run": run}


@app.put("/api/scenarios/{sid}")
def scenario_edit(sid: int, body: SpecBody, u=Depends(user), s=Depends(db)):
    from app.sim import service as sim
    return sim_call(sim.update, s, sid, body.spec, u).data


@app.post("/api/scenarios/{sid}/run")
def scenario_run(sid: int, body: HashBody, u=Depends(user), s=Depends(db)):
    """Confirm (the shown hash must be current) and queue."""
    from app.sim import service as sim
    return sim_call(sim.run, s, sid, body.spec_hash, u).data


@app.get("/api/sims")
def sims(limit: int = 50, u=Depends(user), s=Depends(db)):
    rows = s.scalars(select(ToolRun).where(ToolRun.kind.in_(["sim", "xcheck"])).order_by(ToolRun.created_at.desc()).limit(min(limit, 200)))
    return [{"id": r.id, "kind": r.kind, "status": r.status, "name": (r.summary or {}).get("name") or (r.summary or {}).get("status"),
             "verdict": (r.summary or {}).get("verdict"), "scenario": r.args[0] if r.kind == "sim" and r.args and isinstance(r.args[0], int) else None,
             "user": r.user, "at": r.finished_at or r.created_at} for r in rows if not auth.is_test_user(r.user)]


TARGET_APPROVERS = {x.strip() for x in os.environ.get("TARGET_APPROVERS", "harsha").split(",") if x.strip()}


@app.get("/api/targets")
def design_targets(u=Depends(user), s=Depends(db)):
    """Design targets with their reasons and the reviewer's latest decision (records are append-only)."""
    from app.sim import targets
    out = []
    for tid, t in targets.load().items():
        d = targets.decision(s, tid)
        hist = s.scalars(select(ReviewAction).where(ReviewAction.target == f"design_target:{tid}").order_by(ReviewAction.at)).all()
        out.append({**t, "decision": d and {"action": d.action, "user": d.user, "at": d.at},
                    "history": [{"action": h.action, "user": h.user, "comment": h.comment, "at": h.at} for h in hist]})
    return {"targets": out, "can_approve": u in TARGET_APPROVERS, "approvers": sorted(TARGET_APPROVERS)}


class TargetDecision(BaseModel):
    action: str
    comment: str | None = None


@app.post("/api/targets/{tid}")
def design_target_decision(tid: str, body: TargetDecision, u=Depends(user), s=Depends(db)):
    from app.sim import targets
    if tid not in targets.load():
        raise HTTPException(404, "no such design target")
    if u not in TARGET_APPROVERS:
        raise HTTPException(403, f"only {', '.join(sorted(TARGET_APPROVERS))} may approve design targets")
    if body.action not in ("accept", "reject", "comment"):
        raise HTTPException(422, "action must be accept, reject or comment")
    s.add(ReviewAction(target=f"design_target:{tid}", user=u, action=body.action, comment=(body.comment or "").strip()[:2000] or None))
    return {"ok": True}


@app.get("/api/runs/{rid}/plot/{name}")
def run_plot(rid: str, name: str, u=Depends(user)):
    """A plot a run saved (e.g. the KO-18 FET power profile), login required."""
    if not re.fullmatch(r"[a-z0-9-]{8,64}", rid) or not re.fullmatch(r"[a-z0-9_]{1,40}\.png", name):
        raise HTTPException(404, "no such plot")
    p = os.path.join(DATA_DIR, "runs", rid, name)
    if not os.path.exists(p):
        raise HTTPException(404, "no such plot")
    return FileResponse(p, media_type="image/png")


@app.post("/api/runs/{kind}")
def start_run(kind: str, u=Depends(user), s=Depends(db)):
    if kind not in ("erc", "drc", "verify"):
        raise HTTPException(404)
    job = enqueue_once(s, kind, user=u)
    if job is None:
        return {"queued": False, "detail": f"a {kind.upper()} run is already queued or running"}
    return {"queued": True, "job": job}
