"""Simulation results as rule results: the latest judged run of each simulation (loops, brake, DRV-07, scenarios with
criteria) is brought into every verification run, with its model validation re-checked now (a model changed since the
run is no longer validated)."""
from sqlalchemy import select

from app.core.db import session
from app.core.evidence import Evidence
from app.core.models import ToolRun
from app.rules.engine import Result, method

TEST_PREFIX = "test-"


@method("sim:latest")
def latest(ctx, rule):
    from app.sim import models
    out, seen = [], set()
    with session() as s:
        runs = s.scalars(select(ToolRun).where(ToolRun.kind == "sim", ToolRun.status == "done").order_by(ToolRun.finished_at.desc())).all()
        for r in runs:
            sm = r.summary or {}
            name = sm.get("name")
            if not name or name in seen or not sm.get("criteria") or (r.user or "").startswith(TEST_PREFIX):
                continue
            seen.add(name)
            for c in sm["criteria"]:
                detail = dict(c.get("detail") or {})
                detail["models"] = [{**mi, "validated": bool(models.validation(s, mi["id"]))} for mi in detail.get("models", [])]
                detail["subject"] = name
                status = c["status"] if c["status"] in ("FAIL", "NEEDS-REVIEW") else "PASS"
                out.append(Result(rule.id, status, c["message"], check_ids=sm.get("check_ids", []),
                                  evidence=[Evidence(**e) for e in c.get("evidence", [])], estimates=c.get("estimates", []),
                                  margin=c.get("margin"), detail=detail))
    return out
