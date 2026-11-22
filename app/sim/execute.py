"""Run a confirmed scenario: extract the circuit, run every variant (nominal, sweep, Monte Carlo), measure, judge each
criterion on the worst case across variants, and store a ToolRun (kind sim) whose results go through the same evidence
guard as every rule (models must be validated; behavioral models and tolerance defaults are estimates; uncited or
unapproved limits never pass)."""
import json
import os
import re
from datetime import datetime, timezone

from app.core.db import DATA_DIR, session
from app.core.evidence import Evidence, cap
from app.core.models import Scenario as ScenarioRow
from app.core.models import ToolRun
from app.kicad_runs import new_run_id
from app.rules import data, engine
from app.rules.engine import Result
from app.sim import measure, models, netlist, runner
from app.sim.scenario import Scenario

MAX_POINTS = 2000


def probe_expr(p, x):
    def v(net):
        return f"v({x['nodes'].get(net) or netlist.node(net)})"

    def i(net):
        src = x["sources"].get(net)
        if not src:
            raise ValueError(f"i({net}): the net has no binding source")
        return f"(-i({src}))"  # current delivered by the source into the circuit
    if p.v:
        return v(p.v)
    if p.i:
        return i(p.i)
    out = re.sub(r"\bv\(\s*([^)]+?)\s*\)", lambda m: v(m.group(1)), p.expr)
    return re.sub(r"\bi\(\s*([^)]+?)\s*\)", lambda m: i(m.group(1)), out)


def measure_one(meas, xs, ys, vec=None):
    a = meas.args
    if meas.fn == "phase_margin":  # needs the phase vector too (args.phase = its probe name)
        return measure.phase_margin(xs, ys, vec[a["phase"]])[1]
    if meas.fn in ("final",):
        return measure.final(xs, ys)
    if meas.fn in ("average", "maximum", "minimum"):
        return getattr(measure, meas.fn)(xs, ys, a.get("t0"), a.get("t1"))
    if meas.fn == "integral":
        return measure.integral(xs, ys, a.get("t0"), a.get("t1"))
    if meas.fn == "duration_above":
        return measure.duration_above(xs, ys, a["level"], a.get("t0"), a.get("t1"))
    if meas.fn == "crossing":
        return measure.crossing(xs, ys, a["level"], a.get("rising", True), a.get("start"))
    if meas.fn == "rise_time":
        return measure.rise_time(xs, ys, a["low"], a["high"])
    if meas.fn == "settling":
        return measure.settling(xs, ys, a["target"], a["band"], a.get("t0", 0.0))
    if meas.fn == "corner":
        return measure.corner(xs, ys, a.get("drop", 3.0))
    raise ValueError(f"measurement {meas.fn} needs a dedicated bench (phase margin: loop benches, step 4)")


def variants(spec):
    v = spec.variation
    out = [("nominal", spec.bindings, None)]
    for val in v.sweep_values:
        out.append((f"{v.sweep_net}={val}", {**spec.bindings, v.sweep_net: val}, None))
    for k in range(v.monte_carlo):
        out.append((f"mc{k + 1}", spec.bindings, v.seed * 1000 + k))
    return out


def decimate(xs, ys):
    step = max(1, len(xs) // MAX_POINTS)
    return xs[::step], ys[::step]


def judge(spec, values, rid, est, model_info):
    """One Result per criterion, on the worst case across variants."""
    out = []
    for c in spec.criteria:
        vals = [v for v in values[c.measurement] if v is not None]
        if not vals:
            out.append(Result("sim", "NEEDS-REVIEW", f"{c.measurement}: not measured (the waveform never reached it)",
                              check_ids=spec.check_ids, evidence=[Evidence(label="TOOL-VERIFIED", tool="sim", run_id=rid,
                                                                             excerpt=f"{spec.name}: {c.measurement} not measured")]))
            continue
        lo, hi = min(vals), max(vals)
        ok = (c.min is None or lo >= c.min) and (c.max is None or hi <= c.max)
        margins = ([(lo - c.min) / abs(c.min)] if c.min not in (None, 0) else []) + ([(c.max - hi) / abs(c.max)] if c.max not in (None, 0) else [])
        margin = min(margins) if margins else None
        rng = f"{lo:.4g}" if lo == hi else f"{lo:.4g}–{hi:.4g} over {len(vals)} variants"
        limit = " to ".join(x for x in (c.min is not None and f"≥ {c.min:g}", c.max is not None and f"≤ {c.max:g}") if x)
        ev = [Evidence(label="TOOL-VERIFIED", tool="sim", run_id=rid, excerpt=cap(f"{spec.name}: {c.measurement} = {rng}"))]
        detail = {"models": model_info}
        if c.source.kind == "cite":
            ev.append(data.citation(c.source.cite))
        elif c.source.kind == "target":
            from app.sim import targets
            ok_target, why = targets.status(c.source.target)
            if not ok_target:
                detail["uncited_requirement"] = [why]
            else:
                detail["approved_target"] = why
        else:
            detail["uncited_requirement"] = [c.source.why or f"limit for {c.measurement} not cited"]
        out.append(engine.guard(Result(
            "sim", "PASS" if ok else "FAIL", f"{spec.name}: {c.measurement} {rng} vs {limit}" + (f"; margin {margin:.1%}" if margin is not None else ""),
            check_ids=spec.check_ids, evidence=ev, estimates=list(est), margin=None if margin is None else round(margin, 4), detail=detail)))
    return out


def execute(scenario_id, user="system", design_root=None):
    """Run a confirmed scenario; returns the ToolRun id."""
    from app.ingest.model import build_model
    from app.services import active_version
    with session() as s:
        row = s.get(ScenarioRow, scenario_id)
        if row is None or row.state != "confirmed":
            raise ValueError(f"scenario {scenario_id} is not confirmed: show the spec and confirm it first")
        spec, h = Scenario(**row.spec), row.spec_hash
        root = design_root or os.path.join(DATA_DIR, "design", active_version(s).id)
        rid = new_run_id("sim")
        s.add(ToolRun(id=rid, kind="sim", args=[scenario_id, h], status="running", user=user, tool_version=runner.version(),
                      started_at=datetime.now(timezone.utc)))
    try:
        summary = _run(spec, h, rid, scenario_id, build_model(root))
        status = "done"
    except Exception as e:
        summary, status = {"scenario": scenario_id, "error": str(e)[:2000]}, "error"
    with session() as s:
        r = s.get(ToolRun, rid)
        r.status, r.summary, r.finished_at = status, summary, datetime.now(timezone.utc)
    return rid


def _run(spec, h, rid, scenario_id, m):
    values = {meas.name: [] for meas in spec.measurements}
    est, plot, used, logs = [], None, [], []
    for label, bindings, seed in variants(spec):
        if spec.template:  # a code-built bench: no sweep or Monte Carlo of its parts
            from app.sim import templates
            if label != "nominal":
                continue
            x = templates.bench(m, spec)
        else:
            with session() as s:
                x = netlist.extract(m, spec.refs, bindings, seed=seed, session=s, overrides=spec.models)
        used = used or x["models"]
        est += [e for e in x["estimates"] if e not in est]
        probes = list({p.label(): p for p in spec.probes + [meas.probe for meas in spec.measurements]}.values())
        exprs = [probe_expr(p, x) for p in probes]
        lets = [f"let {p.name} = {e}" for p, e in zip(probes, exprs) if p.expr]
        exprs = [p.name if p.expr else e for p, e in zip(probes, exprs)]
        beh = next((models.model_map()[mid].get("ngbehavior") for mid in x["models"] if models.model_map()[mid].get("ngbehavior")), None)
        analysis = re.sub(r"\{src:([^}]+)\}", lambda mm: x["sources"][mm.group(1)], spec.analysis)  # e.g. "dc {src:VMOT} 45 56 0.01"
        res = runner.run(f"* {spec.name} [{label}]\n" + x["netlist"] + runner.control(analysis + "".join("\n" + l for l in lets), exprs),
                         files=x["files"], ngbehavior=beh)
        if not res["ok"] or not res["vectors"] or not res["vectors"]["x"]:
            raise RuntimeError(f"ngspice failed on {label}: {res['log'][-600:]}")
        vec = {p.label(): res["vectors"][str(k + 1)] for k, p in enumerate(probes)}
        for meas in spec.measurements:
            values[meas.name].append(measure_one(meas, res["vectors"]["x"], vec[meas.probe.label()], vec))
        if plot is None:  # the nominal waveforms, decimated, for the simulation screen and the report
            plot = {"x": decimate(res["vectors"]["x"], res["vectors"]["x"])[0],
                    "series": {lbl: decimate(res["vectors"]["x"], ys)[1] for lbl, ys in vec.items()}}
        logs.append(label)
    with session() as s:
        model_info = [models.describe(s, mid) for mid in used]
    est += [f"ESTIMATE: behavioral model {mi['id']}" for mi in model_info if mi["kind"] == "behavioral"]
    results = judge(spec, values, rid, est, model_info)
    out_dir = os.path.join(DATA_DIR, "runs", rid)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "vectors.json"), "w") as f:
        json.dump(plot, f)
    verdict = max((r.status for r in results), key=engine.STATUSES.index) if results else "NEEDS-REVIEW"
    return {"scenario": scenario_id, "spec_hash": h, "name": spec.name, "variants": logs, "verdict": verdict,
            "measurements": {k: {"nominal": v[0], "min": min((x for x in v if x is not None), default=None),
                                 "max": max((x for x in v if x is not None), default=None)} for k, v in values.items()},
            "criteria": [{"status": r.status, "message": r.message, "margin": r.margin, "estimates": r.estimates,
                          "evidence": [e.model_dump(exclude_none=True) for e in r.evidence], "detail": r.detail} for r in results],
            "models": model_info, "estimates": est, "check_ids": spec.check_ids, "ngspice": runner.version(),
            "how": f"{runner.version()}, '{spec.analysis}', {len(logs)} variant(s)", "vectors": os.path.relpath(out_dir, DATA_DIR)}
