"""Model validation: each model must reproduce one cited datasheet figure within its stated tolerance before any check
may rely on it. Every attempt is a ToolRun (kind model_validation) recording the model's sha256, the figure, the cite,
the accepted range, the measured value and the bench.
    python -m app.sim.validate [MODEL ...]"""
import sys
from datetime import datetime, timezone

from app.core.db import init_db, session
from app.core.models import ToolRun
from app.kicad_runs import new_run_id
from app.sim import models, runner


def validate(mid, user="system", spec_override=None):
    """Run one model's validation bench; returns the ToolRun id (status done, summary.ok True/False) or error."""
    spec = spec_override or models.model_map()[mid]
    v = spec["validation"]
    text, why = (models.behavioral_text(mid, spec), None) if spec["kind"] == "behavioral" else models.model_text(mid)
    rid = new_run_id("modelval")
    summary = {"model": mid, "kind": spec["kind"], "figure": v["figure"], "cite": v["cite"], "accept": v["accept"],
               "tolerance": v["tolerance"], "bench_notes": v.get("bench_notes"), "ngspice": runner.version()}
    with session() as s:
        s.add(ToolRun(id=rid, kind="model_validation", args=[mid], status="running", user=user, tool_version=runner.version(),
                      started_at=datetime.now(timezone.utc)))
    if text is None:
        status, summary = "error", {**summary, "ok": False, "error": why}
    else:
        res = runner.run(v["bench"].replace("{lib}", "model.lib"), files={"model.lib": text}, ngbehavior=spec.get("ngbehavior"))
        val = res["meas"].get(v["measure"].lower())
        lo, hi = v["accept"]
        ok = res["ok"] and val is not None and lo <= val <= hi
        status = "done"
        summary = {**summary, "sha256": models.sha(text), "measured": val, "ok": ok,
                   **({} if ok else {"log_tail": res["log"][-800:]})}
    with session() as s:
        r = s.get(ToolRun, rid)
        r.status, r.summary, r.finished_at = status, summary, datetime.now(timezone.utc)
    return rid


if __name__ == "__main__":
    init_db()
    for mid in sys.argv[1:] or list(models.model_map()):
        rid = validate(mid, user="local")
        with session() as s:
            sm = s.get(ToolRun, rid).summary
        print(f"{rid}  {mid:14} {('PASS' if sm.get('ok') else 'FAIL'):4}  measured {sm.get('measured')} "
              f"accept {sm['accept']}  ({sm['figure']})" + (f"  ERROR {sm['error']}" if sm.get("error") else ""))
