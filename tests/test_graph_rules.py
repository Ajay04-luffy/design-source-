"""Graph rules: small synthetic designs with a known answer, plus the real board's baseline."""
import collections
import json
import os

import pytest

from app.core.db import DESIGN_SOURCE
from app.ingest.model import Model
from app.rules import engine
from app.rules.engine import Context

REF = json.load(open(os.path.join(DESIGN_SOURCE, "docs/schematic-reference/schematic-reference.json")))


def model(parts, pins, pads=None):
    """parts: {ref: value or (value, footprint)}; pins: [(ref, pin, name, type, net)]."""
    m = Model()
    for r, v in parts.items():
        val, fp = v if isinstance(v, tuple) else (v, "")
        m.parts[r] = {"value": val, "footprint": fp, "sheet": "power", "fields": {}}
    for r, pin, name, typ, net in pins:
        m.pins.append({"ref": r, "pin": pin, "name": name, "type": typ, "net": net})
        m.nets.setdefault(net, {"cls": "Power" if net.startswith("+") else "Default", "nodes": []})["nodes"].append((r, pin))
    m.pads = pads or {}
    return m


def run(m, rule):
    return engine.run(Context(model=m, ref=REF, run_id="verify-t", root=DESIGN_SOURCE), engine.load_rules(only={rule}))


def test_single_pin_net_catches_lone_label_and_ignores_no_connects():
    m = model({"U1": "X", "R1": "10k"}, [("U1", "1", "A", "input", "LONELY"), ("U1", "2", "B", "input+no_connect", "unconnected-(U1-B)"),
                                          ("R1", "1", "", "passive", "N1"), ("U1", "3", "C", "output", "N1")])
    res = run(m, "single_pin_net")
    assert [(r.status, r.nets) for r in res] == [("FAIL", ["LONELY"])]


def test_floating_input_vs_driven():
    m = model({"U1": "X", "U2": "Y"}, [("U1", "1", "IN", "input", "N1"), ("U2", "1", "IN", "input", "N1"),
                                       ("U1", "2", "IN2", "input", "N2"), ("U2", "2", "OUT", "output", "N2")])
    res = run(m, "floating_input")
    assert {r.nets[0] for r in res if r.status == "FAIL"} == {"N1"}


def test_polarity_flags_reversed_electrolytic():
    m = model({"C1": ("100u", "Capacitor_THT:CP_Radial"), "C2": ("100u", "Capacitor_THT:CP_Radial")},
              [("C1", "1", "", "passive", "+12V"), ("C1", "2", "", "passive", "GND"),
               ("C2", "1", "", "passive", "GND"), ("C2", "2", "", "passive", "+12V")])
    res = {r.refs[0]: r.status for r in run(m, "polarity")}
    assert res == {"C1": "PASS", "C2": "FAIL"}


def test_polarity_series_and_clamp_diodes():
    m = model({"D1": "SS14", "D2": "SS14", "D3": "SMBJ33CA"},
              [("D1", "1", "K", "passive", "+3V3"), ("D1", "2", "A", "passive", "+5V"),      # OR-ing: anode on the higher rail
               ("D2", "1", "K", "passive", "+5V"), ("D2", "2", "A", "passive", "+3V3"),      # reversed series diode
               ("D3", "1", "K", "passive", "+24V"), ("D3", "2", "A", "passive", "GND")])     # clamp: cathode on the rail
    res = {r.refs[0]: r.status for r in run(m, "polarity")}
    assert res == {"D1": "PASS", "D2": "FAIL", "D3": "PASS"}


def test_pull_resistors_open_collector_without_pull_fails():
    m = model({"U1": "LM393", "U2": "X", "R1": "10k"},
              [("U1", "1", "OUT", "open_collector", "FLT"), ("U2", "1", "IN", "input", "FLT"),
               ("U1", "2", "OUT2", "open_collector", "FLT2"), ("R1", "1", "", "passive", "FLT2"), ("R1", "2", "", "passive", "+3V3"),
               ("U2", "2", "VDD", "power_in", "+3V3")])
    res = {r.nets[0]: r.status for r in run(m, "pull_resistors")}
    assert res == {"FLT": "FAIL", "FLT2": "PASS"}


def test_rail_source_through_series_parts_but_not_jumpers():
    m = model({"J1": "IN", "F1": "fuse", "L1": "10u", "JP1": "sel", "U1": "load"},
              [("J1", "1", "", "passive", "VIN_RAW"), ("F1", "1", "", "passive", "VIN_RAW"), ("F1", "2", "", "passive", "+24V"),
               ("U1", "1", "VCC", "power_in", "+24V"),
               ("JP1", "1", "", "passive", "+24V"), ("JP1", "2", "", "passive", "+5V"), ("U1", "2", "VCC2", "power_in", "+5V")])
    res = {r.nets[0]: r.status for r in run(m, "rail_source")}
    assert res["+24V"] == "PASS" and res["+5V"] == "FAIL"  # J1.1 is a cited source; the jumper is never crossed


@pytest.fixture(scope="module")
def baseline():
    from app.ingest.model import build_model
    m = build_model(DESIGN_SOURCE)
    return engine.run(Context(model=m, ref=REF, run_id="verify-t", root=DESIGN_SOURCE))


def test_real_board_baseline(baseline):
    by = collections.defaultdict(collections.Counter)
    for r in baseline:
        by[r.rule_id][r.status] += 1
    assert by["single_pin_net"] == {"PASS": 1} and by["floating_input"] == {"PASS": 1}
    assert by["rail_source"] == {"PASS": 61} and by["polarity"]["FAIL"] == 0
    assert by["pull_resistors"]["FAIL"] == 0
    assert by["erc_attention"] == {"BLOCKED": 1}  # no ERC summary in the context
    vs = [r for r in baseline if r.rule_id == "power_pin_rail" and r.message.startswith("U14.33 VS ")]
    assert vs[0].status == "NEEDS-REVIEW" and vs[0].margin == pytest.approx(0.0255, abs=1e-3)  # DRV-04: 53.6 V vs 55 V
    assert all(any(e.label == "DATASHEET-CITED" for e in r.evidence) for r in baseline if r.rule_id == "power_pin_rail" and r.status == "PASS")
    assert [r.nets for r in baseline if r.rule_id == "voltage_domain" and r.status != "PASS"] == [["RGB"]]


def test_every_pass_has_evidence(baseline):
    assert all(r.evidence for r in baseline if r.status == "PASS")


def test_decoupling_part_without_board_pads_needs_review():
    """A schematic-only IC (no footprint on the board) is reported, never a crash (found by mutation 4)."""
    from app.rules.engine import Context, load_rules, run
    m = model({"U1": "IC", "C1": "100n"}, [("U1", "1", "VCC", "power_in", "+3V3"), ("U1", "2", "GND", "power_in", "GND"),
                                          ("C1", "1", "", "passive", "+3V3"), ("C1", "2", "", "passive", "GND")])
    m.pads = {"C1.1": {"x": 0, "y": 0}, "C1.2": {"x": 1, "y": 0}}
    res = run(Context(model=m, ref={}, run_id="t", root="."), load_rules(only={"decoupling"}))
    assert [r.status for r in res] == ["NEEDS-REVIEW"] and "no pad" in res[0].message


def test_power_pin_rail_net_name_rail_is_a_plus_minus_10_percent_estimate():
    from app.rules.engine import Context, load_rules, run
    parts = {"U1": "74LVC1G08 SOT-23-5", "U2": "74LVC1G08 SOT-23-5", "U3": "74LVC1G08 SOT-23-5"}
    m = model(parts, [("U1", "5", "VCC", "power_in", "+3V3"), ("U2", "5", "VCC", "power_in", "+5V"), ("U3", "5", "VCC", "power_in", "+12V")])
    res = {r.refs[0]: r for r in run(Context(model=m, ref={}, run_id="t", root="."), load_rules(only={"power_pin_rail"}))}
    # 1.65-5.5 V part: 2.97-3.63 V leaves 34 % to 5.5 V and 44 % to 1.65 V -> PASS under the 30 % estimate rule
    assert res["U1"].status == "PASS" and res["U1"].margin >= 0.3 and any("±10%" in e for e in res["U1"].estimates)
    assert res["U2"].status == "NEEDS-REVIEW" and res["U2"].margin == 0  # 5 V ±10 % reaches the 5.5 V maximum exactly
    assert res["U3"].status == "FAIL"  # even 12 V nominal is above 5.5 V
