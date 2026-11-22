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
