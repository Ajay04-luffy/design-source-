"""PWR-16: brake-clamp trip and hysteresis on the board circuit (TL431 reference U5, LM393 comparator U6 with the 2.2 M
hysteresis resistor, BRK_12V from the D10 zener and Q7 follower), swept up and down in VMOT."""
from app.core.db import DESIGN_SOURCE

PARTS = ["U5", "U6", "R35", "C32", "R36", "R37", "R39", "R38", "C33", "D10", "R34", "C29", "Q7", "R33", "C30", "C31"]
TMC_VS = {"file": "docs/datasheets/U14_TMC5160A-TA-T_C516354.pdf", "page": 120, "match": "exact",
          "excerpt": "Supply voltage for motor and bridge VVS 10 55 V"}


def spec(direction):
    up = direction == "up"
    probe = {"v": "BRK_GATE"}
    meas = {"name": "trip_up" if up else "release", "fn": "crossing", "probe": probe, "args": {"level": 5.0, "rising": up}}
    crit = ({"measurement": "trip_up", "max": 55.0, "source": {"kind": "cite", "cite": TMC_VS}} if up else
            {"measurement": "release", "min": 50.0, "source": {"kind": "target", "target": "brake_release_above_supply"}})
    return {"name": f"PWR-16 brake clamp {'trip (VMOT rising)' if up else 'release (VMOT falling)'}", "refs": PARTS,
            "bindings": {"VMOT": "V 45", "BRK_GATE": "open"},
            "analysis": "dc {src:VMOT} 45 58 0.005" if up else "dc {src:VMOT} 58 45 -0.005",
            "probes": [probe, {"v": "BRK_12V"}], "measurements": [meas], "criteria": [crit],
            "variation": {"monte_carlo": 10, "seed": 16}, "check_ids": ["PWR-16"],
            "notes": "DC sweep; resistor tolerances by Monte Carlo (1 % default where none is printed: estimate); "
                     "TL431 Vref spread and LM393 offset are not in the models (Phase 3 calculator covers them)"}


if __name__ == "__main__":
    from app.core.db import init_db
    from app.sim.hotswap import run
    init_db()
    res = {d: run(spec(d)) for d in ("up", "down")}
    for d, r in res.items():
        print(d, r["run"], r["status"], r["measurements"], r["error"] and r["error"][:300])
    up, dn = (res[d]["measurements"] for d in ("up", "down"))
    if up and dn:
        print(f"hysteresis (nominal): {up['trip_up']['nominal'] - dn['release']['nominal']:.3f} V; "
              f"worst-case trip {up['trip_up']['max']:.3f} V, worst-case release {dn['release']['min']:.3f} V")
