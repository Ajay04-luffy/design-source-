import json
import os

import pytest

from app.core.db import DESIGN_SOURCE
from app.core.evidence import Evidence
from app.rules import engine
from app.rules.engine import Result

REF = json.load(open(os.path.join(DESIGN_SOURCE, "docs/schematic-reference/schematic-reference.json")))
EV = Evidence(label="TOOL-VERIFIED", tool="verify", run_id="verify-1")


def test_checks_map_covers_all_111_exactly_once():
    cm = engine.load_checks_map()
    ids = [c["id"] for c in REF["checks"]]
    assert sorted(cm) == sorted(ids) and len(ids) == 111
    assert {c["method"] for c in cm.values()} <= {"rules", "human", "prototype"}
    assert all(c["rules"] for c in cm.values() if c["method"] == "rules")
    assert sum(c["method"] == "prototype" for c in cm.values()) == 5


def test_pass_without_evidence_is_not_a_pass():
    r = engine.guard(Result("x", "PASS", "ok"))
    assert r.status == "NEEDS-REVIEW" and "no tool or datasheet evidence" in r.message


def test_design_notes_and_open_conditions_never_pass():
    from app.core.evidence import Evidence
    note = Evidence(label="DATASHEET-CITED", file="docs/schematic-reference/schematic-reference.json", section="power_tree")
    assert note.label == "DESIGN-NOTE" and note.match is None  # relabelled: not a vendor document
    assert engine.guard(Result("x", "PASS", "ok", evidence=[note])).status == "NEEDS-REVIEW"
    based = engine.guard(Result("x", "PASS", "ok", evidence=[EV], detail={"design_note_basis": ["current rule 6 mm"]}))
    assert based.status == "NEEDS-REVIEW" and "design-note" in based.message
    for st in ("not met", "unverified"):
        r = engine.guard(Result("x", "PASS", "ok", evidence=[EV], detail={"conditions": [{"text": "VPROG = 4 V", "status": st}]}))
        assert r.status == "NEEDS-REVIEW" and "VPROG = 4 V" in r.message
    for st in ("met", "range"):
        assert engine.guard(Result("x", "PASS", "ok", evidence=[EV], detail={"conditions": [{"text": "c", "status": st}]})).status == "PASS"


@pytest.mark.parametrize("margin,status", [(0.29, "NEEDS-REVIEW"), (None, "NEEDS-REVIEW"), (0.30, "PASS"), (0.8, "PASS")])
def test_estimate_needs_30_percent_margin(margin, status):
    r = engine.guard(Result("x", "PASS", "ok", evidence=[EV], estimates=["ESTIMATE: 0.1 pF/mm"], margin=margin))
    assert r.status == status


def test_estimate_rule_does_not_soften_a_fail():
    assert engine.guard(Result("x", "FAIL", "bad", evidence=[EV], estimates=["ESTIMATE"], margin=-0.2)).status == "FAIL"


def test_fix_is_labelled_ai_reasoning():
    assert engine.guard(Result("x", "FAIL", "bad", evidence=[EV], fix="add a 100 nF cap")).fix.startswith("AI reasoning:")


def test_rollup_worst_wins():
    res = [Result("a", "PASS", "", check_ids=["PWR-01"], evidence=[EV]), Result("b", "NEEDS-REVIEW", "", check_ids=["PWR-01"]),
           Result("c", "FAIL", "", check_ids=["PWR-02"]), Result("d", "PASS", "", check_ids=["PWR-02"]),
           Result("e", "BLOCKED", "", check_ids=["CM5-12"]), Result("f", "NEEDS-REVIEW", "", check_ids=["CM5-12"])]
    assert engine.rollup(res, {"PWR-01", "PWR-02", "CM5-12", "PWR-03"}) == {"PWR-01": "NEEDS-REVIEW", "PWR-02": "FAIL", "CM5-12": "BLOCKED"}


def test_fingerprint_is_stable():
    a = Result("decoupling", "FAIL", "", refs=["U11", "C1"], nets=["+3V3"])
    b = Result("decoupling", "FAIL", "", refs=["C1", "U11"], nets=["+3V3"])
    assert a.fingerprint == b.fingerprint


def test_per_pin_subject_separates_fingerprints():
    a = Result("power_pin_rail", "FAIL", "U11.6 VBAT on +3V3: x", refs=["U11"], nets=["+3V3"], detail={"subject": "U11.6 VBAT on +3V3"})
    b = Result("power_pin_rail", "FAIL", "U11.15 VDD on +3V3: x", refs=["U11"], nets=["+3V3"], detail={"subject": "U11.15 VDD on +3V3"})
    assert a.fingerprint != b.fingerprint
    assert Result("r", "FAIL", "m", refs=["U1"]).fingerprint == "r|U1|"  # rules without a subject keep their ids


def test_a_fail_against_an_unestablished_limit_is_needs_review():
    r = engine.guard(Result("x", "FAIL", "OV trip 49.8 V vs >= 50 V", evidence=[EV], detail={"uncited_requirement": ["design target vmot_window pending reviewer approval"]}))
    assert r.status == "NEEDS-REVIEW" and "would fail" in r.message
