"""Hot-swap simulations on the board's own circuits (U2/Q3 on VIN, U4/Q6 on VMOT): inrush, start-up into a short,
the vendor-vs-behavioral cross-check (owner rule, 22 Nov 2026) and the KO-18 FET energy profile.

Cross-check rule: the syntax-translated vendor model decides when it is validated *and* runs the board circuit; when it
can't run it, the behavioral model decides (labelled estimate) and the vendor run is recorded as "could not run on the
board circuit". If both ran and differ by more than 15 % on inrush peak, start-up time or power limit, the result is
NEEDS-REVIEW with both values. A reduced bench (resistive load, smaller output capacitance, same gate network) gives a
partial cross-check: agreement there is supporting evidence only."""
import json
import os
from datetime import datetime, timezone

from app.core.db import DATA_DIR, DESIGN_SOURCE, session
from app.core.models import ToolRun
from app.kicad_runs import new_run_id
from app.sim import models, service
from app.sim.execute import execute

THRESHOLD = 0.15
VENDOR, BEHAVIORAL = "TPS2493_TR", "TPS2493_BEH"

CIRCUITS = {  # parts around each controller, read from the netlist (see the Phase 3 notes in CLAUDE.md)
    "U2": dict(fet="Q3", parts=["U2", "Q3", "D1", "R1", "R2", "R3", "C5", "R4", "R5", "R6", "C6", "C7", "R7", "R8", "C8", "R9"],
               vin="VIN_P", vout="+24V", sense="VIN_S", div="HSI_DIV", open=["FLT_VIN", "IMON_VIN"], timer="HSI_TMR"),
    "U4": dict(fet="Q6", parts=["U4", "Q6", "D6", "R17", "R18", "R19", "C18", "R20", "R21", "R22", "C19", "C20", "R23", "R24", "C21", "R25"],
               vin="VMOT_P", vout="VMOT", sense="VMOT_S", div="HSM_DIV", open=["FLT_VMOT", "IMON_VMOT"], timer="HSM_TMR"),
}
DIODE_DROP = 0.5  # the UV/OV divider is fed through a 1N4148W from the input (PWR-10: "0.5 V diode drop included")


def output_caps(m, net, ceramic_only=False):
    caps = sorted(p["ref"] for p in m.pins_on(net) if p["ref"].startswith("C") and {q["net"] for q in m.pins_of(p["ref"])} == {net, "GND"})
    return [c for c in caps if m.parts[c]["footprint"].startswith("Capacitor_SMD:C_")] if ceramic_only else caps


def spec(m, u, kind, vin, model, reduced=False):
    c = CIRCUITS[u]
    caps = output_caps(m, c["vout"], ceramic_only=reduced)
    load = {"inrush": "R 24" if u == "U2" else "R 52", "short": "R 1"}[kind]
    pfet = {"expr": f"(v({c['sense']}) - v({c['vout']})) * i({c['vin']})", "name": "pfet"}
    common = {"refs": c["parts"] + caps, "models": {u: model},
              "bindings": {c["vin"]: f"V PWL(0 0 1m {vin})", c["div"]: f"V PWL(0 0 1m {vin - DIODE_DROP})", c["vout"]: load,
                           **{n: "open" for n in c["open"]}},
              "notes": ("reduced bench: ceramic output capacitors only" if reduced else "board circuit") + f"; {u} model forced to {model}"}
    tag = f"{u} {'reduced bench' if reduced else 'board circuit'} [{model}]"
    if kind == "inrush":
        return {**common, "name": f"Hot-swap inrush {vin:g} V, 1 A load, {tag}", "analysis": "tran 20u 250m", "check_ids": ["PWR-09"],
                "probes": [{"v": c["vout"]}, {"i": c["vin"]}, pfet],
                "measurements": [{"name": "inrush_peak", "fn": "maximum", "probe": {"i": c["vin"]}, "args": {"t0": 2e-3}},
                                 {"name": "t_start", "fn": "crossing", "probe": {"v": c["vout"]}, "args": {"level": 0.9 * vin}},
                                 {"name": "p_fet_peak", "fn": "maximum", "probe": pfet}]}
    return {**common, "name": f"Hot-swap start-up into a 1 ohm short at {vin:g} V, {tag}", "analysis": "tran 5u 40m",
            "check_ids": ["PWR-07", "PWR-08", "PWR-09"],
            "probes": [{"v": c["vout"]}, {"i": c["vin"]}, {"v": c["timer"]}, pfet],
            "measurements": [{"name": "p_fet_peak", "fn": "maximum", "probe": pfet, "args": {"t0": 1.2e-3}},
                             {"name": "e_fet", "fn": "integral", "probe": pfet},
                             {"name": "t_dissipating", "fn": "duration_above", "probe": pfet, "args": {"level": 1.0}},
                             {"name": "t_fault", "fn": "crossing", "probe": {"v": c["timer"]}, "args": {"level": 3.9}}]}


def run(sc, user="system"):
    with session() as s:
        env = service.create(s, sc, user)
        sid, h = env.data["id"], env.data["spec_hash"]
    with session() as s:
        service.confirm(s, sid, h, user)
    rid = execute(sid, user=user)
    with session() as s:
        r = s.get(ToolRun, rid)
        return {"scenario": sid, "run": rid, "status": r.status, "measurements": (r.summary or {}).get("measurements"),
                "error": (r.summary or {}).get("error")}


def compare(a, b, keys):
    out = {}
    for k in keys:
        va, vb = (a["measurements"] or {}).get(k, {}).get("nominal"), (b["measurements"] or {}).get(k, {}).get("nominal")
        diff = abs(va - vb) / max(abs(va), abs(vb)) if None not in (va, vb) and max(abs(va), abs(vb)) > 0 else None
        out[k] = {"vendor": va, "behavioral": vb, "diff": None if diff is None else round(diff, 4),
                  "agree": diff is not None and diff <= THRESHOLD}
    return out


def crosscheck(m, u, kind, vin, keys, reduced=False, user="system"):
    """Run both models; record which decides and whether they agree. Returns the ToolRun id (kind xcheck)."""
    ven, beh = run(spec(m, u, kind, vin, VENDOR, reduced), user), run(spec(m, u, kind, vin, BEHAVIORAL, reduced), user)
    with session() as s:
        vendor_validated = bool(models.validation(s, VENDOR))
    vendor_ran = ven["status"] == "done"
    deciding = VENDOR if vendor_validated and vendor_ran and not reduced else BEHAVIORAL
    cmp_ = compare(ven, beh, keys) if vendor_ran and beh["status"] == "done" else {}
    if reduced:
        status = "supporting evidence only (reduced bench)"
    elif not vendor_ran:
        status = "vendor model could not run on the board circuit: behavioral decides (estimate)"
    elif cmp_ and not all(v["agree"] for v in cmp_.values()):
        status = "NEEDS-REVIEW: vendor and behavioral differ by more than 15 %"
    else:
        status = "models agree within 15 %"
    rid = new_run_id("xcheck")
    summary = {"controller": u, "kind": kind, "vin": vin, "reduced": reduced, "deciding_model": deciding,
               "vendor": {k: ven[k] for k in ("run", "status", "error")} | ({"note": "could not run on the board circuit"} if not vendor_ran else {}),
               "behavioral": {k: beh[k] for k in ("run", "status")}, "comparison": cmp_, "status": status, "threshold": THRESHOLD}
    with session() as s:
        s.add(ToolRun(id=rid, kind="xcheck", args=[u, kind, vin, reduced], status="done", user=user, summary=summary,
                      started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc)))
    return rid


def plot_short(run_id, title, out_name="fet_power.png"):
    """FET power and timer voltage against time, from the run's stored (decimated) waveforms."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    d = os.path.join(DATA_DIR, "runs", run_id)
    with open(os.path.join(d, "vectors.json")) as f:
        v = json.load(f)
    t = [x * 1e3 for x in v["x"]]
    timer = next(k for k in v["series"] if k.endswith("_TMR)"))
    fig, ax = plt.subplots(figsize=(8, 3.6), dpi=130)
    ax.plot(t, v["series"]["pfet"], color="#b91c1c", label="FET power (W)")
    ax.set_xlabel("time (ms)")
    ax.set_ylabel("FET power (W)")
    ax2 = ax.twinx()
    ax2.plot(t, v["series"][timer], color="#1d4ed8", linewidth=1, label="TIMER (V)")
    ax2.axhline(4.0, color="#1d4ed8", linestyle="--", linewidth=0.8)
    ax2.set_ylabel("TIMER (V)")
    ax.set_title(title, fontsize=9)
    fig.legend(loc="upper left", fontsize=8, bbox_to_anchor=(0.08, 0.9))
    fig.tight_layout()
    path = os.path.join(d, out_name)
    fig.savefig(path)
    plt.close(fig)
    return path



# --- partial cross-check on a reduced bench (owner rule): the translated vendor model converges only without the
# board's VDMOS FET and bulk capacitance, so this bench keeps U2's own gate network, PROG, UV/OV and timer values but
# uses TI's IRF540NS (shipped in the same vendor file), 10 uF and a resistive load. Agreement here is supporting only.
REDUCED = """* reduced hot-swap bench [{mid}] {kind}
.include tps.lib
{extra_inc}VIN VIN 0 PWL(0 0 1m 24)
VDIV DIV 0 PWL(0 0 1m 23.5)
RS VIN SNS 2.5m
RG GATE G 10
RCG GATE CG 1k
CG CG 0 100n
XQ SNS G OUT IRF540NS
COUT OUT 0 10u
RL OUT 0 {rload}
RUV1 DIV UV 205k
RUV2 UV OV 5.1k
RUV3 OV 0 10k
RP1 REF PROG 100k
RP2 PROG 0 12.4k
CT TIM 0 10n
XU REF FLT NC OV GATE PG PROG TIM VIN IMON SNS UV OUT 0 {sub}
RI IMON 0 10k
RF FLT 0 1meg
"""
REDUCED_NOTES = ("U2 gate network (10 ohm, 1k + 100 nF), PROG 100k/12.4k, UV/OV 205k/5.1k/10k, 10 nF timer, 2.5 mohm sense; "
                 "TI IRF540NS instead of Q3; 10 uF output; resistive load")


def reduced_run(mid, kind, user="system"):
    """One reduced-bench run, stored as a ToolRun (kind sim); returns (run id, measurements or None, error)."""
    from app.sim import measure, runner
    vendor, _ = models.model_text(VENDOR)  # the vendor file also carries TI's IRF540NS
    files = {"tps.lib": vendor}
    extra = ""
    if mid == BEHAVIORAL:
        files["beh.lib"], extra = models.model_text(BEHAVIORAL)[0], ".include beh.lib\n"
    net = REDUCED.format(mid=mid, kind=kind, extra_inc=extra, rload="24" if kind == "inrush" else "1",
                         sub="TPS2493" if mid == VENDOR else "TPS2493_BEH")
    analysis = "tran 20u 150m" if kind == "inrush" else "tran 5u 40m"
    res = runner.run(net + runner.control(analysis + "\nlet iin = -i(vin)\nlet pfet = (v(sns) - v(out)) * iin", ["v(out)", "iin", "pfet", "v(tim)"]),
                     files=files, ngbehavior="psa", timeout=900)
    rid = new_run_id("sim")
    meas, err = None, None
    if res["ok"] and res["vectors"] and res["vectors"]["x"]:
        t, vout, iin, pfet, tim = (res["vectors"][k] for k in ("x", "1", "2", "3", "4"))
        meas = ({"inrush_peak": measure.maximum(t, iin, 2e-3), "t_start": measure.crossing(t, vout, 21.6)} if kind == "inrush" else
                {"p_fet_peak": measure.maximum(t, pfet, 1.2e-3), "e_fet": measure.integral(t, pfet), "t_fault": measure.crossing(t, tim, 3.9)})
    else:
        err = res["log"][-600:]
    with session() as s:
        s.add(ToolRun(id=rid, kind="sim", args=["reduced", mid, kind], status="done" if meas else "error", user=user,
                      summary={"name": f"reduced hot-swap bench {kind} [{mid}]", "bench": REDUCED_NOTES, "measurements": meas, "error": err,
                               "models": [mid, "IRF540NS (TI, vendor file)"]},
                      started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc)))
    return rid, meas, err


def reduced_crosscheck(kind, keys, user="system"):
    runs = {mid: reduced_run(mid, kind, user) for mid in (VENDOR, BEHAVIORAL)}
    cmp_ = compare({"measurements": {k: {"nominal": v} for k, v in (runs[VENDOR][1] or {}).items()}},
                   {"measurements": {k: {"nominal": v} for k, v in (runs[BEHAVIORAL][1] or {}).items()}}, keys)
    rid = new_run_id("xcheck")
    summary = {"controller": "U2", "kind": kind, "vin": 24, "reduced": True, "bench": REDUCED_NOTES, "deciding_model": BEHAVIORAL,
               "vendor": {"run": runs[VENDOR][0], "status": "done" if runs[VENDOR][1] else "error"},
               "behavioral": {"run": runs[BEHAVIORAL][0], "status": "done" if runs[BEHAVIORAL][1] else "error"},
               "comparison": cmp_, "threshold": THRESHOLD,
               "status": "partial cross-check (reduced bench): supporting evidence only; " +
                         ("agree within 15 %" if cmp_ and all(v["agree"] for v in cmp_.values()) else "differ or incomplete")}
    with session() as s:
        s.add(ToolRun(id=rid, kind="xcheck", args=["U2", kind, 24, True], status="done", user=user, summary=summary,
                      started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc)))
    return rid


if __name__ == "__main__":
    from app.core.db import init_db
    from app.ingest.model import build_model
    init_db()
    m = build_model(DESIGN_SOURCE)
    for args in (("U2", "inrush", 24, ["inrush_peak", "t_start"], False), ("U2", "short", 24, ["p_fet_peak"], False)):
        rid = crosscheck(m, *args)
        with session() as s:
            sm = s.get(ToolRun, rid).summary
        print(rid, sm["kind"], "board |", sm["status"], "| decides", sm["deciding_model"], "| vendor", sm["vendor"].get("note", sm["vendor"]["status"]))
    for kind, keys in (("inrush", ["inrush_peak", "t_start"]), ("short", ["p_fet_peak"])):
        rid = reduced_crosscheck(kind, keys)
        with session() as s:
            sm = s.get(ToolRun, rid).summary
        print(rid, kind, "reduced |", sm["status"])
        for k, v in sm["comparison"].items():
            print(f"    {k:12} vendor {v['vendor']}  behavioral {v['behavioral']}  diff {v['diff']}  agree {v['agree']}")
