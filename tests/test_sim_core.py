"""SPICE sanity on textbook circuits with known answers, measurements, and the netlister on the real board."""
import math

import pytest

from app.sim import measure, netlist, runner


def sim(body, analysis, vectors):
    r = runner.run("* test\n" + body + runner.control(analysis, vectors))
    assert r["ok"], r["log"][-500:]
    return r["vectors"]


def test_rc_lowpass_corner_is_one_over_two_pi_rc():
    r, c = 1e3, 159.155e-9  # fc = 1 / (2 pi R C) = 1.000 kHz
    v = sim(f"V1 in 0 AC 1\nR1 in out {r}\nC1 out 0 {c}\n", "ac dec 200 10 100k", ["vdb(out)"])
    assert measure.corner(v["x"], v["1"]) == pytest.approx(1 / (2 * math.pi * r * c), rel=0.01)


def test_divider_and_time_measurements():
    v = sim("V1 in 0 PULSE(0 10 1m 1u 1u 10 20)\nR1 in out 3k\nR2 out 0 1k\nC1 out 0 1u\n", "tran 1u 12m", ["v(out)"])  # 11 time constants after the step
    assert measure.final(v["x"], v["1"]) == pytest.approx(2.5, rel=1e-3)  # 10 V x 1k / 4k
    tau = 750 * 1e-6  # (3k || 1k) x 1 uF
    assert measure.rise_time(v["x"], v["1"], 0, 2.5) == pytest.approx(math.log(9) * tau, rel=0.02)  # 10-90 % = tau ln 9


def test_ldo_dropout_point():
    """Behavioral 3.3 V LDO with 0.3 V dropout: the output is 2 % low when Vin = 0.98 x 3.3 + 0.3 = 3.534 V."""
    v = sim("V1 in 0 0\nB1 out 0 V = min(3.3, max(V(in) - 0.3, 0))\nRL out 0 33\n", "dc V1 0 5 0.001", ["v(out)"])
    assert measure.crossing(v["x"], v["1"], 0.98 * 3.3) == pytest.approx(3.534, abs=0.002)


def test_phase_margin_of_a_known_loop():
    """Integrator (unity at 1 kHz) with a pole at 1 kHz: |T| = 1 at 786 Hz, phase -90 - atan(0.786) -> PM 51.8 deg."""
    body = ("V1 in 0 AC 1\nG1 0 a in 0 1\nC1 a 0 {c}\nR2 a 0 1e12\nE2 b 0 a 0 1\nR3 b out 1k\nC3 out 0 {c3}\n"
            .format(c=1 / (2 * math.pi * 1e3), c3=1 / (2 * math.pi * 1e3 * 1e3)))
    v = sim(body, "ac dec 200 10 100k\nlet ph = 180/pi*cph(v(out))", ["vdb(out)", "ph"])
    fc, pm = measure.phase_margin(v["x"], v["1"], v["2"])
    assert pm == pytest.approx(51.8, abs=1.0) and fc == pytest.approx(786, rel=0.02)  # |T| = 1 at f = 786 Hz


@pytest.fixture(scope="module")
def board():
    from app.core.db import DESIGN_SOURCE
    from app.ingest.model import build_model
    return build_model(DESIGN_SOURCE)


def test_netlister_real_divider_needs_its_boundary_bound(board):
    with pytest.raises(netlist.Unbound) as e:
        netlist.extract(board, ["R49", "R50"])
    assert "+12V" in str(e.value) and "B12_FB" in str(e.value)  # both nets also reach parts outside the selection
    x = netlist.extract(board, ["R49", "R50"], {"+12V": "V 12", "B12_FB": "open"})
    r = runner.run("* R49/R50\n" + x["netlist"] + runner.control("op", ["v(N_B12_FB)"], "let vfb = v(N_B12_FB)\nprint vfb"))
    assert r["ok"] and r["meas"]["vfb"] == pytest.approx(12 * 10 / 150, rel=1e-4)  # 0.8 V: the regulation point


def test_netlister_refuses_parts_without_a_model(board):
    with pytest.raises(ValueError, match="no model"):
        netlist.extract(board, ["U5"], {})  # TL431: behavioral model not added yet


def test_mlcc_dc_bias_derating_is_a_labelled_estimate(board):
    """C11 (4.7u 100V ceramic on +24V): 1 - 0.8 x 24/100 = 80.8 % retained; C10 (470u electrolytic) unchanged."""
    x = netlist.extract(board, ["C11", "C10"], {"+24V": "V 24"})
    c11 = next(l for l in x["netlist"].splitlines() if l.startswith("CC11 "))
    assert float(c11.split()[-1]) == pytest.approx(4.7e-6 * (1 - 0.8 * 24 / 100), rel=1e-6)
    assert any("DC-bias derating" in e for e in x["estimates"])
    c10 = next(l for l in x["netlist"].splitlines() if l.startswith("CC10 "))
    assert float(c10.split()[-1]) == pytest.approx(470e-6, rel=1e-9)
    raw = netlist.extract(board, ["C11"], {"+24V": "V 24"}, derate=False)
    assert float(next(l for l in raw["netlist"].splitlines() if l.startswith("CC11 ")).split()[-1]) == pytest.approx(4.7e-6)
