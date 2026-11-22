import copy
import json
import os

import pytest
from sqlalchemy import func, select

from app.core import graph as kg
from app.core.db import DESIGN_SOURCE
from app.core.models import Block, Check, Component, Finding, Net, Pin
from app.ingest import kicad
from app.ingest import validate as val
from app.ingest.blocks import build_blocks

SRC = DESIGN_SOURCE
REF = json.load(open(os.path.join(SRC, "docs/schematic-reference/schematic-reference.json")))
PARTLIST = {p["ref"]: p for p in json.load(open(os.path.join(SRC, "hw/mainboard/partlist.json")))}
NETLIST = json.load(open(os.path.join(SRC, "hw/mainboard/netlist.json")))


def test_parser_counts():
    comps, nets, sheets = kicad.parse_netlist(os.path.join(SRC, "hw/mainboard/mainboard.net"))
    assert len(comps) == 1179 and len(sheets) == 22 and len(nets) == 973
    assert sum(len(v) >= 2 for v in nets.values()) == 802
    assert sum(map(len, nets.values())) == 3914
    fps, pads, stackup = kicad.parse_pcb(os.path.join(SRC, "hw/v2/mainboard.kicad_pcb"))
    assert len(fps) == 1187 and stackup is False
    assert sorted(set(fps) - set(comps)) == [f"H{i}" for i in range(1, 9)]
    assert pads["U10.3"] == "V3IN"
    assert len(kicad.parse_schematics(os.path.join(SRC, "hw/mainboard"))) == 1179


def test_sexp_strings_and_escapes():
    assert kicad.sexp('(a "x \\"y\\"" (b 1))') == ["a", 'x "y"', ["b", "1"]]


def test_validate_clean_package_has_only_info_findings():
    findings, facts = val.validate(SRC, REF, PARTLIST, NETLIST)
    assert {f["severity"] for f in findings} == {"info"}
    assert sorted({f["id"] for f in findings}) == ["ING-MD5-MISSING", "ING-PATH"]
    assert facts["counts"]["connected_pins"] == 3743


@pytest.mark.parametrize("mutate, fid", [
    (lambda pl, nl, ref: pl["R1"].__setitem__("value", "99k"), "ING-VALUE"),
    (lambda pl, nl, ref: pl["U10"]["pins"].__setitem__("3", "WRONG"), "ING-PINMAP"),
    (lambda pl, nl, ref: nl["V3IN"].remove("D17.1"), "ING-NETS"),
    (lambda pl, nl, ref: ref["parts"].pop("C1"), "ING-REF-REFJSON"),
    (lambda pl, nl, ref: ref["parts"]["U10"]["fields"].__setitem__("LCSC", "C0"), "ING-FIELD"),
])
def test_validate_catches_injected_mismatch(mutate, fid):
    pl, nl, ref = copy.deepcopy(PARTLIST), copy.deepcopy(NETLIST), copy.deepcopy(REF)
    mutate(pl, nl, ref)
    findings, _ = val.validate(SRC, ref, pl, nl)
    assert fid in {f["id"] for f in findings}


def test_validate_catches_pcb_net_conflict(monkeypatch):
    fps, pads, st = kicad.parse_pcb(os.path.join(SRC, "hw/v2/mainboard.kicad_pcb"))
    pads = dict(pads, **{"U10.3": "+5V"})
    monkeypatch.setattr(kicad, "parse_pcb", lambda p: (fps, pads, st))
    findings, _ = val.validate(SRC, REF, PARTLIST, NETLIST)
    assert "ING-PCB-NET" in {f["id"] for f in findings}


def test_blocks_match_overview():
    blocks, part_block = build_blocks(REF)
    assert len(blocks) == 12 and len(part_block) == 1179
    assert sum(len(b["check_ids"]) for b in blocks) == 111
    by = {b["key"]: b for b in blocks}
    assert len(by["drv"]["refs"]) == 500 and len(by["power"]["refs"]) == 187
    assert "V3IN" in by["power"]["rails"] and "USB_MCU_DP" in by["mcu"]["interfaces"]["usb"]


def test_db_rows(ingested, db):
    vid = ingested[0]
    assert db.scalar(select(func.count()).select_from(Component).where(Component.version_id == vid)) == 1187
    assert db.scalar(select(func.count()).select_from(Pin).where(Pin.version_id == vid)) == 3914
    assert db.scalar(select(func.count()).select_from(Net).where(Net.version_id == vid)) == 973
    assert db.scalar(select(func.count()).select_from(Block).where(Block.version_id == vid)) == 12
    assert db.scalar(select(func.count()).select_from(Check)) == 111
    assert db.get(Check, "CM5-12").status == "BLOCKED"
    assert db.get(Finding, "KO-03").check_id == "CM5-09"


def test_graph_roundtrip_and_trace(ingested, db):
    vid = ingested[0]
    pins = [dict(ref=p.ref, pin=p.pin, net=p.net) for p in db.scalars(select(Pin).where(Pin.version_id == vid))]
    blocks = [dict(key=b.key, interfaces=b.interfaces) for b in db.scalars(select(Block).where(Block.version_id == vid))]
    g = kg.load(db, vid, pins, blocks)
    assert {"net:V3IN"} <= set(g["comp:U10"])
    assert {"comp:D17", "comp:D18"} <= set(g["net:V3IN"])
    path = kg.trace(g, "U10", "J54", via_rails=True)
    assert "comp:D18" in path and "net:VBUS_C" in path
    with pytest.raises(Exception):
        kg.trace(g, "U10", "J54")  # rails excluded: no signal path from the buck to the USB-C jack
    assert "net:GND" not in kg.trace(g, "U11", "U12")


def test_seed_ingest_excerpts_hold(ingested, db):
    """The TOOL-VERIFIED 'ingest' excerpts in known_findings.yaml must be true of the ingested data."""
    vid = ingested[0]
    def nets_of(ref):
        return {p.net for p in db.scalars(select(Pin).where(Pin.version_id == vid, Pin.ref == ref))}
    assert nets_of("R270") == {"+24V", "ESTOP_A"}
    io = {f"{p.ref}.{p.pin}" for p in db.scalars(select(Pin).where(Pin.version_id == vid, Pin.net == "+24V_IO"))}
    assert io == {"F9.2", "C339.1", "JP1.3"}
    cm5 = {f"{p.ref}.{p.pin}" for p in db.scalars(select(Pin).where(Pin.version_id == vid, Pin.net == "CM5_3V3"))}
    assert {"J57.84", "J57.86", "F16.1", "F17.1", "U40.27", "TP14.1"} <= cm5
    assert db.scalar(select(Component.value).where(Component.version_id == vid, Component.ref == "F16")) == "PTC 500mA"
    assert ingested[2]["has_stackup"] is False


def test_seed_index_and_lock_excerpts_hold():
    import csv
    idx = list(csv.DictReader(open(os.path.join(SRC, "docs/datasheets/INDEX.csv"), encoding="utf-8")))
    check = {r["reference"].split(",")[0]: r["check"] for r in idx}
    assert "series" in check["Y1"] and "series" in check["Y2"] and "series" in check["F3"] and "series" in check["F12"]
    assert sum("MISSING" in r["check"] for r in idx) == 0  # J5/J55/U32 supplied by the owner on 23 Nov
    lock = list(csv.DictReader(open(os.path.join(SRC, ".pcba-workflow/sourcing-lock.csv"), encoding="utf-8")))
    row = {r["reference"].split(",")[0]: r for r in lock}
    assert row["Q3"]["status"] == "USER_REVIEW" and "TO-263-3" in row["Q3"]["evidence_url"]
    assert row["U2"]["status"] == "USER_REVIEW" and "NOT yet compared" in row["U2"]["evidence_url"]
    assert "2*7P" in row["J4"]["mpn"] and "2×5 pin" in row["J4"]["mpn"] and "2x07" in row["J4"]["function"]
    assert sum(r["lifecycle"] == "unknown" for r in lock) == 6


def test_model_from_kicad_sources_matches_reference():
    """Phase 2: the rules' model comes from a fresh kicad-cli netlist export + the board, and must equal Phase 1."""
    import math
    from app.ingest.model import build_model
    m = build_model(SRC)
    assert len(m.parts) == 1179 and len(m.pins) == 3914 and sum(len(n["nodes"]) >= 2 for n in m.nets.values()) == 802
    from app.ingest.model import SUBSCRIPT
    # the model normalises KiCad subscript markup (V_{DD} -> VDD); the reference JSON keeps it raw
    old = {(r, x["pin"]): (x["net"], SUBSCRIPT.sub(r"\1", x["name"]), x["type"]) for r, p in REF["parts"].items() for x in p["pins"]}
    new = {(p["ref"], p["pin"]): (p["net"], p["name"], p["type"]) for p in m.pins}
    assert old == new
    worst = max(math.hypot(x["pad"]["x"] - m.pads[f"{r}.{x['pin']}"]["x"], x["pad"]["y"] - m.pads[f"{r}.{x['pin']}"]["y"])
                for r, p in REF["parts"].items() for x in p["pins"] if x.get("pad"))
    assert worst < 0.01  # mm; footprint rotation applied correctly
    assert len(m.tracks) > 30000 and len(m.vias) > 4000 and m.has_stackup is False
    assert {t["layer"] for t in m.tracks} >= {"F.Cu", "B.Cu", "In2.Cu", "In3.Cu"}
