"""Pulled-forward rules (UART crossing, I2C address/pull-up, track current) on synthetic designs and the real board."""
import collections
import copy
import json
import os

import pytest

from app.core.db import DESIGN_SOURCE
from app.rules import engine
from app.rules.engine import Context
from tests.test_graph_rules import model

REF = json.load(open(os.path.join(DESIGN_SOURCE, "docs/schematic-reference/schematic-reference.json")))


def run(m, rule, ref=REF):
    return engine.run(Context(model=m, ref=ref, run_id="verify-t", root=DESIGN_SOURCE), engine.load_rules(only={rule}))


@pytest.fixture(scope="module")
def board():
    from app.ingest.model import build_model
    return build_model(DESIGN_SOURCE)


def test_uart_real_board_and_swap(board):
    res = {r.message.split(" on ")[0]: r.status for r in run(board, "uart_crossing")}
    assert res["U11 PD8 (USART3_TX)"] == "PASS" and res["U11 PD9 (USART3_RX)"] == "PASS"
    assert res["U11 PA9 (USART1_TX)"] == "NEEDS-REVIEW"  # ends at the J4 header: cable decides
    m2 = copy.deepcopy(board)  # swap the two MCU pins' nets (as the TX/RX label swap mutation does)
    a = next(p for p in m2.pins if p["ref"] == "U11" and p["name"] == "PD8")
    b = next(p for p in m2.pins if p["ref"] == "U11" and p["name"] == "PD9")
    a["net"], b["net"] = b["net"], a["net"]
    for n in m2.nets.values():
        n["nodes"] = [x for x in n["nodes"] if x[0] != "U11" or x[1] not in (a["pin"], b["pin"])]
    m2.nets[a["net"]]["nodes"].append(("U11", a["pin"]))
    m2.nets[b["net"]]["nodes"].append(("U11", b["pin"]))
    res2 = {r.message.split(" on ")[0]: r.status for r in run(m2, "uart_crossing")}
    assert res2["U11 PD8 (USART3_TX)"] == "FAIL" and res2["U11 PD9 (USART3_RX)"] == "FAIL"


def eeprom(ref, straps):
    return [(ref, "1", "A0", "input", straps[0]), (ref, "2", "A1", "input", straps[1]), (ref, "3", "A2", "input", straps[2]),
            (ref, "5", "SDA", "bidirectional", "I2C_SDA"), (ref, "6", "SCL", "input", "I2C_SCL"), (ref, "8", "VCC", "power_in", "+3V3")]


def test_i2c_address_clash_and_distinct():
    parts = {"U1": "24C32 SOIC-8", "U2": "24C32 SOIC-8", "R1": "2.2k", "R2": "2.2k"}
    pulls = [("R1", "1", "", "passive", "I2C_SDA"), ("R1", "2", "", "passive", "+3V3"), ("R2", "1", "", "passive", "I2C_SCL"), ("R2", "2", "", "passive", "+3V3")]
    same = model(parts, eeprom("U1", ["GND"] * 3) + eeprom("U2", ["GND"] * 3) + pulls)
    r = run(same, "i2c_address")[0]
    assert r.status == "FAIL" and "0x50" in r.message and set(r.refs) == {"U1", "U2"}
    diff = model(parts, eeprom("U1", ["GND"] * 3) + eeprom("U2", ["+3V3", "GND", "GND"]) + pulls)
    r = run(diff, "i2c_address")[0]
    assert r.status == "PASS" and "0x50" in r.message and "0x51" in r.message


def test_i2c_pullup_100k_fails_2k2_passes(board):
    res = {r.nets[0]: r for r in run(board, "i2c_pullup")}
    sda = res["I2C_SDA"]  # U12's 8 pF is specified at Vcc = 5.0 V and 25 °C; U12 runs on 3.3 V
    assert sda.status == "NEEDS-REVIEW" and sda.margin >= 0.3 and "Vcc = 5.0V: not met" in sda.message
    dsi = res["DSI_SDA"]  # no conditioned capacitance there, but the 300 ns limit itself is not cited (UM10204 not in docs/)
    assert dsi.status == "NEEDS-REVIEW" and "requirement not cited" in dsi.message and "UM10204" in dsi.message
    assert all(r.status != "PASS" for r in res.values())
    m2 = copy.deepcopy(board)
    m2.parts["R73"]["value"] = "100k"
    r = {x.nets[0]: x for x in run(m2, "i2c_pullup")}["I2C_SDA"]
    # 2.7 us is far over any I2C mode, but the limit itself is uncited until UM10204 is in docs/ (owner rule): not a FAIL
    assert r.status == "NEEDS-REVIEW" and r.detail["rise_ns"] > 1000 and "would fail" in r.message


def pcb_model(width, layer="F.Cu", zone=False, pad_mm=(6.5, 3.0)):
    """Two power-path terminals (2920 fuse pads) joined by one track; optional pour bridging them."""
    m = model({"F1": "fuse", "F2": "fuse"}, [("F1", "1", "", "passive", "+24V_HTR"), ("F2", "1", "", "passive", "+24V_HTR")])
    pad = lambda x: {"x": x, "y": 0.0, "net": "+24V_HTR", "w": pad_mm[0], "h": pad_mm[1], "angle": 0, "kind": "smd", "shape": "rect",
                     "layers": ["F.Cu"], "footprint": "Fuse:Fuse_2920_7451Metric"}
    m.pads = {"F1.1": pad(0.0), "F2.1": pad(20.0)}
    m.tracks = [{"net": "+24V_HTR", "layer": layer, "width": width, "x1": 0, "y1": 0, "x2": 20, "y2": 0}]
    m.vias = [] if layer in ("F.Cu", "B.Cu") else [{"net": "+24V_HTR", "x": x, "y": 0.0, "size": 0.8, "drill": 0.4} for x in (0, 0.5, 1.0, 19, 19.5, 20)]
    m.zones = [{"net": "+24V_HTR", "layer": "F.Cu", "polygon": [(-1, -5), (21, -5), (21, 5), (-1, 5)]}] if zone else []
    return m


RULES = {"current_rules": [{"net_regex": "^\\+24V_HTR$", "min_width_outer_mm": 6.0, "family": "heater bus 16 A"}]}


def test_track_current_narrow_fails_wide_passes_pour_bridges():
    assert run(pcb_model(0.3), "track_current", RULES)[0].status == "FAIL"
    wide = run(pcb_model(8.0), "track_current", RULES)[0]  # meets it with 33 %, but the 6 mm rule is the designer's own note
    assert wide.status == "NEEDS-REVIEW" and wide.margin >= 0.3 and "design-note" in wide.message
    thin_margin = run(pcb_model(6.5), "track_current", RULES)[0]
    assert thin_margin.status == "NEEDS-REVIEW"  # meets 6 mm, but under the 30 % margin the copper estimate demands
    assert run(pcb_model(0.3, zone=True), "track_current", RULES)[0].status != "FAIL"  # the pour carries the current


def test_track_current_inner_layer_needs_double_width():
    big = (10.0, 10.0)  # the terminal pads themselves must survive the erosion (as real power pads/pours do)
    assert run(pcb_model(8.0, layer="In2.Cu", pad_mm=big), "track_current", RULES)[0].status == "FAIL"   # needs 12 mm at half weight
    r = run(pcb_model(16.0, layer="In2.Cu", pad_mm=big), "track_current", RULES)[0]  # 16 vs 12: meets it
    assert r.status == "NEEDS-REVIEW" and r.margin >= 0.3


def test_track_current_real_board(board):
    res = {r.nets[0]: r for r in run(board, "track_current")}
    for n in ("USBA1_VBUS", "USBA2_VBUS", "VBUS_C", "+5V_IO"):
        assert res[n].status == "FAIL" and res[n].detail["narrowest_mm"] < res[n].detail["need_mm"]
    assert res["CM5_3V3"].status == "FAIL" and res["CM5_3V3"].detail["narrowest_mm"] == 0  # open link at J57.78 (KO-01)
    assert res["HE0_P"].status == "FAIL" and res["HE0_P"].detail["narrowest_mm"] == 3.45  # 0 % tolerance, as hc_check.py
    assert all(r.status != "PASS" for r in res.values())  # the required widths are design notes: never a PASS
