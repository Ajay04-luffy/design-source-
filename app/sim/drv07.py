"""DRV-07: bridge switching times against the break-before-make (BBM) time. The TMC5160 gate outputs drive the bridge
MOSFETs directly through the board's 10 ohm resistors (e.g. U14.39 LA1 -> R86 -> Q10). Behavioral TMC5160 gate driver
(cited ISLPON per DRVSTRENGTH, RONL/RONH) and the BSC070N10NS5 model (validated on Rds(on) at 6 V and Qg); inductive
turn-off at the motor peak current with a clamp diode to the 48 V rail. DRVSTRENGTH and BBM are firmware registers:
the reset defaults are evaluated, all labelled. Requirement: the off-going FET has switched (VDS at 90 % of the rail)
within the BBM time with ~30 % headroom (datasheet p.18); reset BBM = 2 clock cycles x 83 ns (OTP default 2; 4 is longer)."""
from datetime import datetime, timezone

from app.core.db import session
from app.core.evidence import Evidence, cap
from app.core.models import ToolRun
from app.kicad_runs import new_run_id
from app.rules import data, engine
from app.rules.engine import Result
from app.rules.values import parse_value
from app.sim import measure, models, runner

VS, I_PEAK = 48.0, 6.5  # motor supply; 4.6 A RMS = 6.5 A peak (DRV-05)
BBM_DEFAULT = 2 * 83e-9
HEADROOM = 1.3
BBM_CITES = [
    {"file": "docs/datasheets/U14_TMC5160A-TA-T_C516354.pdf", "page": 36, "match": "exact",
     "excerpt": "BBMCLKS: 0..15: Digital BBM time in clock cycles (typ. 83ns)"},
    {"file": "docs/datasheets/U14_TMC5160A-TA-T_C516354.pdf", "page": 18, "match": "exact", "excerpt": "Ensure ~30% headroom"},
]
STRENGTH = {0: "isl0", 2: "isl2", 3: "isl3"}
SIDE = {"low side (RONL)": ("ronl", "R86"), "high side (RONH)": ("ronh", "R85")}


def bench(isl, ron, rg):
    return f"""* DRV-07 switching
.include gd.lib
.include q.lib
VVG VG 0 12
VIN IN 0 PULSE(1 0 1u 1n 1n 3u 10u)
VSUP VS 0 {VS}
ILOAD VS SW {I_PEAK}
DCL SW VS dcl
.model dcl D(Is=1e-9 Rs=5m)
XD GD VG 0 IN TMC5160_GD PARAMS: ISL={isl} RON={ron}
RG GD G {rg}
XQ SW G 0 BSC070N10NS5
"""


def run(m, user="system"):
    gd, q = models.model_text("TMC5160_GD")[0], models.model_text("BSC070N10NS5")[0]
    p = models.model_map()["TMC5160_GD"]["params"]
    out = []
    with session() as s:
        mi = [models.describe(s, "TMC5160_GD"), models.describe(s, "BSC070N10NS5")]
    for side, (ron_key, rg_ref) in SIDE.items():
        rg = parse_value(m.parts[rg_ref]["value"])
        for strength, isl_key in STRENGTH.items():
            res = runner.run(bench(p[isl_key]["value"], p[ron_key]["value"], rg) + runner.control("tran 0.2n 5u", ["v(sw)", "v(g)"]),
                             files={"gd.lib": gd, "q.lib": q})
            t, vds = res["vectors"]["x"], res["vectors"]["1"]
            t_off = measure.crossing(t, vds, 0.9 * VS, start=1e-6) - 1e-6
            limit = BBM_DEFAULT / HEADROOM
            rid = new_run_id("sim")
            ev = [Evidence(label="TOOL-VERIFIED", tool="sim", run_id=rid, excerpt=cap(f"DRV-07 {side}, DRVSTRENGTH={strength}: turn-off {t_off * 1e9:.1f} ns"))]
            ev += [data.citation(c) for c in BBM_CITES] + [data.citation(p[ron_key]["cite"])]
            r = engine.guard(Result("sim", "PASS" if t_off <= limit else "FAIL",
                                    f"DRV-07 {side}, DRVSTRENGTH={strength}, Rg {rg_ref} {rg:g} ohm: turn-off to 90 % VDS {t_off * 1e9:.1f} ns vs "
                                    f"default BBM {BBM_DEFAULT * 1e9:.0f} ns / 1.3 headroom = {limit * 1e9:.0f} ns",
                                    check_ids=["DRV-07"], evidence=ev, margin=round((limit - t_off) / limit, 4),
                                    estimates=["ESTIMATE: behavioral TMC5160 gate driver (typical currents and resistances)",
                                               "ESTIMATE: DRVSTRENGTH and BBM are firmware registers: reset defaults assumed (BBMCLKS OTP default 2)",
                                               f"ESTIMATE: inductive load as {I_PEAK} A constant current, {VS:g} V rail"]
                                              + (["ESTIMATE: high-side gate driven ground-referenced (the floating source node is not modelled)"]
                                                 if "high" in side else []),
                                    detail={"models": mi, "t_off_ns": round(t_off * 1e9, 1), "strength": strength, "side": side}))
            with session() as s:
                s.add(ToolRun(id=rid, kind="sim", args=["drv07", side, strength], status="done", user=user, tool_version=runner.version(),
                              summary={"name": f"DRV-07 {side} DRVSTRENGTH={strength}", "verdict": r.status,
                                       "measurements": {"t_off_ns": {"nominal": round(t_off * 1e9, 2)}},
                                       "criteria": [{"status": r.status, "message": r.message, "margin": r.margin, "estimates": r.estimates,
                                                     "evidence": [e.model_dump(exclude_none=True) for e in r.evidence], "detail": r.detail}],
                                       "models": mi, "check_ids": ["DRV-07"]},
                              started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc)))
            out.append((rid, r))
    return out


if __name__ == "__main__":
    from app.core.db import DESIGN_SOURCE, init_db
    from app.ingest.model import build_model
    init_db()
    for rid, r in run(build_model(DESIGN_SOURCE)):
        print(rid, r.status, r.message)
