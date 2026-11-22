"""Scenario lifecycle for MCP and the web UI: create (draft) -> confirm -> run (queued sim job) -> result."""
from datetime import datetime, timezone

from pydantic import ValidationError

from app.core.evidence import Envelope, Evidence, explain, view_url
from app.core.models import Scenario as Row
from app.core.models import ToolRun
from app.services import NotFound
from app.sim.scenario import Scenario


def parse(spec):
    try:
        return Scenario(**spec)
    except ValidationError as e:
        raise NotFound("invalid scenario spec: " + "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())[:900])


def preflight(sc):
    """Fail early on what would fail the run: unknown parts, parts without a model, unbound boundary nets."""
    if sc.template:
        from app.sim import templates
        if sc.template not in templates.TEMPLATES:
            raise NotFound(f"unknown bench template {sc.template!r}")
        return
    from app.core.db import DESIGN_SOURCE
    from app.ingest.model import build_model
    from app.sim import netlist
    try:
        netlist.extract(build_model(DESIGN_SOURCE), sc.refs, sc.bindings)
    except ValueError as e:
        raise NotFound(str(e))


def envelope(row, summary):
    return Envelope(verdict="INFO", summary=summary,
                    data={"id": row.id, "state": row.state, "spec_hash": row.spec_hash, "spec": row.spec,
                          "confirmed_by": row.confirmed_by},
                    explain_to_user=explain([], extra=[
                        "Show the user this spec (circuit, bindings, analysis, measurements, limits and their sources) and "
                        "run it only after they agree: pass spec_hash to run_scenario, or they press Confirm in the review app."]),
                    view_url=view_url() .rstrip("/") + f"/sim/{row.id}")


def create(s, spec, user):
    sc = parse(spec)
    preflight(sc)
    row = Row(name=sc.name, spec=sc.model_dump(), spec_hash=sc.digest(), state="draft", created_by=user)
    s.add(row)
    s.flush()
    return envelope(row, f"scenario {row.id} '{sc.name}' saved as a draft (hash {row.spec_hash}); not run yet")


def update(s, sid, spec, user):
    row = s.get(Row, sid)
    if row is None:
        raise NotFound(f"no scenario {sid}")
    sc = parse(spec)
    preflight(sc)
    row.spec, row.spec_hash, row.name, row.state, row.confirmed_by, row.confirmed_at = sc.model_dump(), sc.digest(), sc.name, "draft", None, None
    return envelope(row, f"scenario {sid} edited: a new draft (hash {row.spec_hash}); confirm again before running")


def confirm(s, sid, spec_hash, user):
    row = s.get(Row, sid)
    if row is None:
        raise NotFound(f"no scenario {sid}")
    if spec_hash != row.spec_hash:
        raise NotFound(f"scenario {sid} changed (hash {row.spec_hash}, not {spec_hash}): show the current spec first")
    row.state, row.confirmed_by, row.confirmed_at = "confirmed", user, datetime.now(timezone.utc)
    return row


def run(s, sid, spec_hash, user):
    """Queue a confirmed scenario (passing the shown hash confirms it). Returns the envelope with the job id."""
    from app.worker import enqueue
    row = confirm(s, sid, spec_hash, user)
    job = enqueue(s, "sim", scenario=sid, user=user)
    return Envelope(verdict="INFO", summary=f"scenario {sid} confirmed by {user} and queued (job {job}); call get_sim_result({sid}) in a minute",
                    data={"id": sid, "job": job, "spec_hash": row.spec_hash},
                    explain_to_user=explain([], extra=["Queued only: no result yet. Don't report a verdict until get_sim_result returns one."]),
                    view_url=view_url().rstrip("/") + f"/sim/{sid}")


def latest_run(s, sid):
    from sqlalchemy import select
    return next((r for r in s.scalars(select(ToolRun).where(ToolRun.kind == "sim").order_by(ToolRun.created_at.desc()))
                 if r.args and r.args[0] == sid), None)


def result(s, sid):
    row = s.get(Row, sid)
    if row is None:
        raise NotFound(f"no scenario {sid}")
    r = latest_run(s, sid)
    if r is None or r.status != "done":
        state = "not run yet" if r is None else r.status
        return Envelope(verdict="INFO", summary=f"scenario {sid}: {state}", data={"id": sid, "state": row.state,
                        **({"error": (r.summary or {}).get("error")} if r is not None and r.status == "error" else {})},
                        explain_to_user=explain([]), view_url=view_url().rstrip("/") + f"/sim/{sid}")
    sm = r.summary
    ev = [Evidence(**e) for c in sm["criteria"] for e in c["evidence"]][:8]
    return Envelope(verdict=sm["verdict"] if sm["criteria"] else "INFO",
                    summary=f"scenario {sid} '{sm['name']}': {sm['verdict']} (run {r.id}, {sm['how']})",
                    data={"id": sid, "run_id": r.id, "spec_hash": sm["spec_hash"], "measurements": sm["measurements"],
                          "criteria": [{k: c[k] for k in ("status", "message", "margin")} for c in sm["criteria"]],
                          "models": sm["models"], "estimates": sm["estimates"]},
                    evidence=ev, view_url=view_url().rstrip("/") + f"/sim/{sid}",
                    explain_to_user=explain(ev, extra=["Name each model as Vendor or Behavioral and say whether it is validated; "
                                                       "behavioral models and default tolerances are estimates."]))


def get(s, sid):
    row = s.get(Row, sid)
    if row is None:
        raise NotFound(f"no scenario {sid}")
    return envelope(row, f"scenario {sid} '{row.name}': {row.state} (hash {row.spec_hash})")


def list_models(s):
    """Every model with its kind, label, sha and validation runs (or why it is unavailable)."""
    from app.sim import models
    rows = []
    for mid, spec in models.model_map().items():
        d = models.describe(s, mid)
        rows.append({**d, "for": spec.get("match"), **({"not_for_checks": spec["not_for_checks"][:160]} if spec.get("not_for_checks") else {})})
    ok = sum(r["validated"] for r in rows)
    from app.core.evidence import explain, view_url
    return Envelope(verdict="INFO", summary=f"{len(rows)} SPICE models, {ok} validated against a cited datasheet figure",
                    data={"models": rows}, view_url=view_url(),
                    explain_to_user=explain([], extra=["Name each model as Vendor or Behavioral; a model that is not validated "
                                                       "cannot support a PASS. Behavioral models are estimates."]))
