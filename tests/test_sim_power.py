"""Power-path simulations on the board circuits: brake trip (PWR-16) and buck loops (PWR-24, GSP-03)."""
import copy

import pytest

from app.core.evidence import Evidence
from app.rules import engine
from app.rules.engine import Result


@pytest.fixture(scope="module")
def board():
    from app.core.db import DESIGN_SOURCE
    from app.ingest.model import build_model
    return build_model(DESIGN_SOURCE)


def test_brake_trip_rising_near_53_6_v(ingested):
    from app.sim import brake, hotswap, validate
    for mid in ("TL431", "LM393", "MMBTA06", "BZT52C12"):
        validate.validate(mid, user="test-sim")
    sc = brake.spec("up")
    sc["variation"] = {"monte_carlo": 0}
    r = hotswap.run(sc, user="test-sim")
    assert r["status"] == "done" and r["measurements"]["trip_up"]["nominal"] == pytest.approx(53.6, abs=0.6)  # check text 53.6 V


def test_u7_loop_crossover_matches_the_design_and_waits_for_the_target(ingested, board):
    from app.sim import loop, validate
    validate.validate("TPS54560_AVG", user="test-sim")
    _, r = loop.run(board, "U7", user="test-sim")
    assert r.detail["crossover_hz"] == pytest.approx(14e3, rel=0.15)  # PWR-24: about 14 kHz
    assert r.status == "NEEDS-REVIEW" and "pending reviewer approval" in r.message
    assert any("slope compensation" in e for e in r.estimates)


def test_internally_compensated_loop_never_decides():
    ev = Evidence(label="TOOL-VERIFIED", tool="sim", run_id="sim-x", excerpt="x")
    r = engine.guard(Result("sim", "PASS", "U10 loop: PM 90°", evidence=[ev], margin=1.0, detail={"internal_compensation": "TPS62933"}))
    assert r.status == "NEEDS-REVIEW" and "internally compensated" in r.message


def test_drv07_bridge_fets_are_driven_by_the_tmc5160_not_the_ucc27524(board):
    """Owner's correction (22 Nov): Q9-Q88 gates reach TMC5160 HA/LA/HB/LB through 10 ohm; the UCC27524s drive heater FETs."""
    tmc = {"HA1", "LA1", "HA2", "LA2", "HB1", "LB1", "HB2", "LB2"}
    for q in ("Q9", "Q10", "Q16", "Q88"):
        g = next(p for p in board.pins_of(q) if p["name"] == "G")["net"]
        r = next(p["ref"] for p in board.pins_on(g) if p["ref"].startswith("R"))
        far = next(p["net"] for p in board.pins_of(r) if p["net"] != g)
        drivers = {(p["ref"], p["name"]) for p in board.pins_on(far) if p["ref"].startswith("U")}
        assert board.parts[r]["value"] == "10R" and any(board.parts[u]["value"].startswith("TMC5160") and n in tmc for u, n in drivers)
    assert all(p["net"].endswith("_DRV") for u in ("U27", "U28") for p in board.pins_of(u) if p["name"].startswith("OUT"))


def test_drv07_turn_off_fits_the_default_bbm_with_headroom(ingested, board):
    from app.sim import drv07, validate
    for mid in ("TMC5160_GD", "BSC070N10NS5"):
        validate.validate(mid, user="test-sim")
    res = drv07.run(board, user="test-sim")
    assert len(res) == 6 and all(r.detail["t_off_ns"] < 128 for _, r in res)
    assert all(r.status == "PASS" and r.margin >= 0.3 for _, r in res)  # estimates, but more than 30 % margin
    assert any("ground-referenced" in e for _, r in res for e in r.estimates)
