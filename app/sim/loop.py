"""Buck loop gain (PWR-24, GSP-03): the TPS54560's first-order current-mode model (cited gm, dc gain, gmps) with each
regulator's own compensation network, feedback divider and DC-bias-derated output capacitors from the netlist, loop
broken at FB. Owner rules: loop results count only for externally compensated parts with cited loop parameters
(TPS54560); internally compensated parts (TPS62933, U10) are always NEEDS-REVIEW. The phase-margin limit is a design
target, NEEDS-REVIEW until the reviewer approves it."""
from datetime import datetime, timezone

from app.core.db import session
from app.core.evidence import Evidence, cap
from app.core.models import ToolRun
from app.kicad_runs import new_run_id
from app.rules import data, engine
from app.rules.calc import output_rail, resistors_between
from app.rules.engine import Result
from app.rules.graph import GND
from app.rules.values import parse_value
from app.sim import measure, models, netlist, runner, targets

LOADS = {"U7": 3.0, "U8": 3.0, "U9": 5.0, "U13": 0.5}  # A: rail current rules (design notes) and GSP-02's estimate for +12V_GATE
CHECKS = {"U7": ["PWR-24"], "U8": ["PWR-24"], "U9": ["PWR-24"], "U13": ["GSP-03"]}


def compensation(m, u):
    comp = next(p["net"] for p in m.pins_of(u) if p["name"] == "COMP")
    on = [q for q in m.pins_on(comp) if q["ref"] != u]
    chf = next(q["ref"] for q in on if q["ref"].startswith("C"))
    rc = next(q["ref"] for q in on if q["ref"].startswith("R"))
    rc_net = next(p["net"] for p in m.pins_of(rc) if p["net"] != comp)
    cc = next(q["ref"] for q in m.pins_on(rc_net) if q["ref"].startswith("C"))
    return rc, cc, chf


def bench(m, u, load_a):
    rail = output_rail(m, u)
    fb = next(p["net"] for p in m.pins_of(u) if p["name"] == "FB")
    top, bot = resistors_between(m, fb, rail)[0], resistors_between(m, fb, GND)[0]
    rc, cc, chf = compensation(m, u)
    vout = 0.8 * (1 + parse_value(m.parts[top]["value"]) / parse_value(m.parts[bot]["value"]))
    caps, est = [], [f"ESTIMATE: load {load_a:g} A on {rail} (rail current rule / GSP-02 estimate)",
                     "ESTIMATE: first-order current-mode model; slope compensation and sampling ignored (datasheet p.29: real crossover lower)"]
    for p in m.pins_on(rail):
        c = p["ref"]
        if c.startswith("C") and {q["net"] for q in m.pins_of(c)} == {rail, GND}:
            keep, note = netlist.dc_bias(m, c, m.parts[c], m.pins_of(c))
            caps.append((c, parse_value(m.parts[c]["value"]) * keep))
            if note and note not in est:
                est.append(note)
    v = lambda r: f"{parse_value(m.parts[r]['value']):g}"
    lines = ["VFBX FBX 0 AC 1", f"XA COMP FBX OUT 0 TPS54560_AVG",
             f"R{rc} COMP RCN {v(rc)}", f"C{cc} RCN 0 {v(cc)}", f"C{chf} COMP 0 {v(chf)}",
             f"RL OUT 0 {vout / load_a:g}", f"R{top} OUT FB {v(top)}", f"R{bot} FB 0 {v(bot)}"]
    lines += [f"C{c} OUT 0 {val:g}" for c, val in caps]
    info = {"rail": rail, "vout": round(vout, 3), "comp": [rc, cc, chf], "divider": [top, bot],
            "cout_derated_uF": round(sum(val for _, val in caps) * 1e6, 1), "load_a": load_a}
    return "\n".join(lines), info, est


def run(m, u, user="system"):
    mid = "TPS54560_AVG"
    text, _ = models.model_text(mid)
    body, info, est = bench(m, u, LOADS[u])
    res = runner.run(f"* loop {u}\n.include avg.lib\n{body}\n" + runner.control(
        "ac dec 200 10 1meg\nlet t = -v(fb)/v(fbx)\nlet tdb = db(t)\nlet tph = 180/pi*cph(t)", ["tdb", "tph"]), files={"avg.lib": text})
    rid = new_run_id("sim")
    if not (res["ok"] and res["vectors"] and res["vectors"]["x"]):
        raise RuntimeError(res["log"][-500:])
    fc, pm = measure.phase_margin(res["vectors"]["x"], res["vectors"]["1"], res["vectors"]["2"])
    ok_t, why = targets.status("buck_phase_margin")
    limit = targets.load()["buck_phase_margin"]["limit"]["min"]
    with session() as s:
        mi = [models.describe(s, mid)]
    detail = {"models": mi, "crossover_hz": fc, "phase_margin_deg": pm, **info}
    if not ok_t:
        detail["uncited_requirement"] = [why]
    ev = [Evidence(label="TOOL-VERIFIED", tool="sim", run_id=rid, excerpt=cap(f"{u} loop: crossover {fc:.4g} Hz, phase margin {pm:.1f} deg")),
          data.citation(models.model_map()[mid]["params"]["gmps"]["cite"])]
    r = engine.guard(Result("sim", "PASS" if pm >= limit else "FAIL",
                            f"{u} -> {info['rail']} loop: crossover {fc / 1e3:.2f} kHz, phase margin {pm:.1f}° vs ≥ {limit}° (design target); "
                            f"Cout {info['cout_derated_uF']} uF after DC-bias derating", check_ids=CHECKS[u], evidence=ev,
                            estimates=est + [f"ESTIMATE: behavioral model {mid}"], margin=round((pm - limit) / limit, 4), detail=detail))
    with session() as s:
        s.add(ToolRun(id=rid, kind="sim", args=["loop", u], status="done", user=user, tool_version=runner.version(),
                      summary={"name": f"{u} loop gain", "verdict": r.status, "measurements": {"crossover_hz": {"nominal": fc}, "phase_margin_deg": {"nominal": pm}},
                               "criteria": [{"status": r.status, "message": r.message, "margin": r.margin, "estimates": r.estimates,
                                             "evidence": [e.model_dump(exclude_none=True) for e in r.evidence], "detail": r.detail}],
                               "models": mi, "check_ids": CHECKS[u]},
                      started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc)))
    return rid, r


if __name__ == "__main__":
    from app.core.db import DESIGN_SOURCE, init_db
    from app.ingest.model import build_model
    init_db()
    m = build_model(DESIGN_SOURCE)
    for u in LOADS:
        rid, r = run(m, u)
        print(rid, r.status, r.message)
