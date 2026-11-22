"""Calculators: textbook numbers, worst case, requirement-based verdicts (the check text never decides)."""
import json
import os

import pytest

from app.core.db import DESIGN_SOURCE
from app.rules import calc, engine
from app.rules.engine import Context, Rule
from tests.test_graph_rules import model

REF = json.load(open(os.path.join(DESIGN_SOURCE, "docs/schematic-reference/schematic-reference.json")))
VREF_CITE = {"file": "docs/datasheets/U7_TPS54560DDAR_C31966.pdf", "page": 5, "match": "exact", "excerpt": "Voltage reference 0.792 0.8 0.808 V"}


def buck(rtop, rbot, consumer="74LVC32", rtop_text=None):
    return model({"U1": "REG", "L1": "4.7u", "R1": rtop_text or rtop, "R2": rbot, "U2": consumer},
                 [("U1", "1", "SW", "output", "SWN"), ("L1", "1", "", "passive", "SWN"), ("L1", "2", "", "passive", "+3V3"),
                  ("U1", "2", "FB", "input", "FBN"), ("R1", "1", "", "passive", "FBN"), ("R1", "2", "", "passive", "+3V3"),
                  ("R2", "1", "", "passive", "FBN"), ("R2", "2", "", "passive", "GND"), ("U2", "14", "VCC", "power_in", "+3V3")])


def run_reg(m, check_text=None):
    rule = Rule(id="regulator_vout", method="calc:regulator_vout", params={"regulators": {
        "U1": {"vref": 0.8, "vref_min": 0.792, "vref_max": 0.808, "checks": ["PWR-25"], "check_text": check_text, "cite": VREF_CITE}}})
    return engine.run(Context(model=m, ref=REF, run_id="verify-t", root=DESIGN_SOURCE), [rule])[0]


def test_textbook_divider_and_worst_case():
    r = run_reg(buck("31.6k", "10k"))
    assert r.detail["vout_nominal"] == pytest.approx(0.8 * (1 + 31.6 / 10), abs=1e-4)          # 3.328 V
    lo = 0.792 * (1 + 31.6 * 0.99 / (10 * 1.01))
    hi = 0.808 * (1 + 31.6 * 1.01 / (10 * 0.99))
    assert r.detail["vout_min"] == pytest.approx(lo, abs=1e-4) and r.detail["vout_max"] == pytest.approx(hi, abs=1e-4)
    assert r.detail["requirement"] == [1.65, 3.6]  # the consumer's cited range, not the check text
    assert len(r.estimates) == 2  # both resistor tolerances are assumptions


def test_requirement_decides_even_when_check_text_agrees():
    r = run_reg(buck("36k", "10k"), check_text="3.68 V")  # the stated number matches the circuit, the circuit is wrong
    assert r.detail["vout_nominal"] == pytest.approx(3.68, abs=1e-3)
    assert r.status == "FAIL" and "information only" in r.message and r.margin < 0


def test_estimate_rule_turns_thin_pass_into_review():
    r = run_reg(buck("31.6k", "10k"))  # inside 1.65-3.6 V but only ~4 % headroom on assumed tolerances
    assert r.status == "NEEDS-REVIEW" and "estimate" in r.message


def test_printed_tolerance_is_not_an_estimate():
    m = model({"R1": "2.5mR 1% 2512"}, [("R1", "1", "", "passive", "A"), ("R1", "2", "", "passive", "B")])
    est = []
    assert calc.r_tol(m, "R1", est) == 0.01 and est == []
    m2 = model({"R1": "10k"}, [("R1", "1", "", "passive", "A"), ("R1", "2", "", "passive", "B")])
    assert calc.r_tol(m2, "R1", est) == 0.01 and est and est[0].startswith("ESTIMATE")


def test_margin_definitions():
    assert calc.margin_upper(3.6, 3.4) == pytest.approx(0.0556, abs=1e-4)
    assert calc.margin_lower(15, 17.8) == pytest.approx(0.157, abs=1e-3)


@pytest.fixture(scope="module")
def real():
    from app.ingest.model import build_model
    m = build_model(DESIGN_SOURCE)
    rules = engine.load_rules(only={"regulator_vout", "hotswap_current_limit", "boot0_level"})
    return {(r.rule_id, r.refs[0]): r for r in engine.run(Context(model=m, ref=REF, run_id="verify-t", root=DESIGN_SOURCE), rules)}


def test_real_board_calculators(real):
    hs = real[("hotswap_current_limit", "U2")]
    assert hs.detail["i_min"] == pytest.approx(0.045 / (0.0025 * 1.01), abs=0.05) and not hs.estimates
    assert hs.detail["load_a"] == 15 and hs.detail["fuse"] == "F1"  # from the fuse value in the netlist, not a design note
    conds = {c["text"]: c for c in hs.detail["conditions"]}
    assert conds["VPROG = 4 V"]["status"] == "not met" and "0.43" in conds["VPROG = 4 V"]["design"]  # 4 V x 12.4k/112.4k
    assert conds["0 ≤ IVREF ≤ 1 mA"]["status"] == "met"
    assert hs.status == "NEEDS-REVIEW" and "VPROG = 4 V: not met" in hs.message
    assert real[("boot0_level", "R418")].status == "PASS"
    assert real[("regulator_vout", "U7")].status == "PASS"
    cm5 = real[("regulator_vout", "U9")]
    assert cm5.status == "NEEDS-REVIEW" and cm5.detail["requirement"] == [4.75, 5.25] and cm5.margin < 0.01
    assert all(r.check_ids for r in real.values())


def test_supply_condition_ignores_design_note_rail_ranges():
    from app.rules import conditions
    from tests.test_graph_rules import model
    m = model({"U1": "reg"}, [("U1", "1", "VIN", "power_in", "+24V"), ("U2", "1", "VIN", "power_in", "VMOT")])
    m.parts["U2"] = {"value": "reg", "footprint": "", "sheet": ""}
    c = [{"text": "VIN = 4.5 to 60V", "kind": "supply", "ref_pin": "VIN", "min": 4.5, "max": 60}]
    assert conditions.evaluate(m, "U1", c)[0]["status"] == "met" and "net name" in conditions.evaluate(m, "U1", c)[0]["design"]
    assert conditions.evaluate(m, "U2", c)[0]["status"] == "unverified"  # VMOT's range is only a design note
