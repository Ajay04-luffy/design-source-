"""Bench templates for "New simulation": each builds a draft scenario spec from the board. Spec templates extract parts
from the design (fully editable); bench templates build their circuit in code (bindings act as the bench's inputs).
A template whose models don't exist yet is listed as unavailable with the reason; nothing is faked."""
from app.rules.calc import output_rail
from app.sim import hotswap, loop

TPS54560 = {"file": "docs/datasheets/U7_TPS54560DDAR_C31966.pdf", "page": 5, "match": "exact", "excerpt": "Voltage reference 0.792 0.8 0.808 V"}


def buck_parts(m, u):
    rail = output_rail(m, u)
    rc, cc, chf = loop.compensation(m, u)
    pins = {p["name"]: p["net"] for p in m.pins_of(u)}
    near = {q["ref"] for n in (pins["BOOT"], pins["EN"], pins["FB"], pins["RT/CLK"], pins["SW"]) for q in m.pins_on(n)} - {u}
    caps = [c for c in hotswap.output_caps(m, rail)]
    return rail, [u, rc, cc, chf] + sorted(near - {rc, cc, chf}) + caps


def buck(m, kind):
    rail, parts = buck_parts(m, "U7")
    base = {"refs": parts, "check_ids": ["PWR-21", "PWR-22"], "probes": [{"v": rail}, {"v": "B12_SW"}]}
    if kind == "startup":
        return {**base, "name": "Buck U7 start-up, 24 V in, 3 A load", "bindings": {"+24V": "V PWL(0 0 100u 24)", rail: "R 4"},
                "analysis": "tran 0.2u 6m",
                "measurements": [{"name": "t_start", "fn": "crossing", "probe": {"v": rail}, "args": {"level": 10.8}},
                                 {"name": "overshoot", "fn": "maximum", "probe": {"v": rail}}],
                "criteria": [{"measurement": "overshoot", "max": 18.0, "source": {"kind": "cite", "cite": {
                    "file": "docs/datasheets/U27_UCC27524DR_C465729.pdf", "page": 6, "match": "exact", "excerpt": "Supply voltage, VDD 4.5 12 18 V"}}}]}
    # starts up first (a DC operating point of the switcher doesn't converge), then steps the load at 5 ms
    return {**base, "name": "Buck U7 load step 0.5 -> 3 A", "bindings": {"+24V": "V PWL(0 0 100u 24)", rail: "I PWL(0 0.5 5m 0.5 5.01m 3)"},
            "analysis": "tran 0.2u 7m",
            "measurements": [{"name": "v_min", "fn": "minimum", "probe": {"v": rail}, "args": {"t0": 5e-3}},
                             {"name": "v_final", "fn": "average", "probe": {"v": rail}, "args": {"t0": 6.5e-3}}]}


def buck_loop_spec(m):
    return {"name": "Buck U7 loop gain (first-order current-mode model)", "template": "buck_loop", "bindings": {"U": "U7", "LOAD": "3"},
            "analysis": "ac dec 200 10 1meg", "check_ids": ["PWR-24"],
            "probes": [{"expr": "db(-v(FB)/v(FBX))", "name": "tdb"}, {"expr": "180/pi*cph(-v(FB)/v(FBX))", "name": "tph"}],
            "measurements": [{"name": "crossover", "fn": "crossing", "probe": {"expr": "db(-v(FB)/v(FBX))", "name": "tdb"}, "args": {"level": 0, "rising": False}},
                             {"name": "phase_margin", "fn": "phase_margin", "probe": {"expr": "db(-v(FB)/v(FBX))", "name": "tdb"}, "args": {"phase": "tph"}}],
            "criteria": [{"measurement": "phase_margin", "min": 45, "source": {"kind": "target", "target": "buck_phase_margin"}}]}


def gate_drive_spec(m):
    return {"name": "Bridge gate drive: low-side turn-off (TMC5160 -> 10 ohm -> BSC070N10NS5)", "template": "gate_drive",
            "bindings": {"DRVSTRENGTH": "2", "SIDE": "low"}, "analysis": "tran 0.2n 5u", "check_ids": ["DRV-07"],
            "probes": [{"v": "SW"}, {"v": "G"}],
            "measurements": [{"name": "t_sw90", "fn": "crossing", "probe": {"v": "SW"}, "args": {"level": 43.2, "start": 1e-6}}]}


TEMPLATES = {
    "hotswap_inrush": ("Hot-swap inrush (U2, 24 V)", lambda m: hotswap.spec(m, "U2", "inrush", 24, hotswap.BEHAVIORAL)),
    "hotswap_short": ("Hot-swap start-up into a short (U2, 24 V)", lambda m: hotswap.spec(m, "U2", "short", 24, hotswap.BEHAVIORAL)),
    "buck_startup": ("Buck start-up (U7 -> +12V)", lambda m: buck(m, "startup")),
    "buck_loadstep": ("Buck load step (U7 -> +12V)", lambda m: buck(m, "loadstep")),
    "buck_loop": ("Buck loop gain (U7)", buck_loop_spec),
    "brake_trip": ("Brake clamp trip (VMOT rising)", lambda m: __import__("app.sim.brake", fromlist=["spec"]).spec("up")),
    "gate_drive": ("Bridge gate drive (DRV-07)", gate_drive_spec),
}
UNAVAILABLE = {"ideal_diode": ("Ideal diode reverse blocking (U1/U3, LM74700)",
                               "no usable LM74700 model: TI's is PSpice-encrypted and no behavioral model exists yet")}


def listing():
    return [{"id": k, "title": t, "available": True} for k, (t, _) in TEMPLATES.items()] + \
           [{"id": k, "title": t, "available": False, "why": why} for k, (t, why) in UNAVAILABLE.items()]


def build_spec(m, tid):
    if tid in UNAVAILABLE:
        raise ValueError(f"template {tid} is unavailable: {UNAVAILABLE[tid][1]}")
    if tid not in TEMPLATES:
        raise ValueError(f"no template {tid!r}")
    return TEMPLATES[tid][1](m)


def bench(m, spec):
    """Circuit of a code-built template -> the same shape as netlist.extract()."""
    from app.sim import drv07, models
    b = spec.bindings
    if spec.template == "buck_loop":
        u = b.get("U", "U7")
        body, info, est = loop.bench(m, u, float(b.get("LOAD", "3")))
        text, _ = models.model_text("TPS54560_AVG")
        return {"netlist": ".include avg.lib\n" + body + "\n", "files": {"avg.lib": text}, "models": ["TPS54560_AVG"],
                "nodes": {n: n for n in ("FB", "FBX", "OUT", "COMP")}, "sources": {}, "estimates": est}
    if spec.template == "gate_drive":
        p = models.model_map()["TMC5160_GD"]["params"]
        isl = p[{"0": "isl0", "2": "isl2", "3": "isl3"}[b.get("DRVSTRENGTH", "2")]]["value"]
        ron = p["ronh" if b.get("SIDE") == "high" else "ronl"]["value"]
        net = drv07.bench(isl, ron, 10.0)
        return {"netlist": net.split("\n", 1)[1], "files": {"gd.lib": models.model_text("TMC5160_GD")[0], "q.lib": models.model_text("BSC070N10NS5")[0]},
                "models": ["TMC5160_GD", "BSC070N10NS5"], "nodes": {n: n for n in ("SW", "G", "GD", "VS", "IN")}, "sources": {},
                "estimates": ["ESTIMATE: behavioral TMC5160 gate driver; DRVSTRENGTH is a firmware register"]}
    raise ValueError(f"unknown bench template {spec.template!r}")
