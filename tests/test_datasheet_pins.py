"""datasheet_pins never passes on page co-occurrence: only pin-table rows on a page naming the footprint's package."""
import copy
import json
import os

import pytest

from app.core.db import DESIGN_SOURCE
from app.rules import engine
from app.rules.datasheet import check_part, find_pair, package_of, package_on_page
from app.rules.engine import Context


@pytest.fixture(scope="module")
def m():
    from app.ingest.model import build_model
    return build_model(DESIGN_SOURCE)


def swapped(m, ref, a, b):
    """A copy of the model where pins a and b of `ref` have their names swapped (a wrong symbol pin map)."""
    m2 = copy.deepcopy(m)
    pa = next(p for p in m2.pins if p["ref"] == ref and p["pin"] == a)
    pb = next(p for p in m2.pins if p["ref"] == ref and p["pin"] == b)
    pa["name"], pb["name"] = pb["name"], pa["name"]
    return m2


def test_exact_part_with_table_passes(m):
    st, msg, ev, d = check_part(DESIGN_SOURCE, m, "U1")
    assert st == "PASS" and d["package_on_page"] and d["page"] == 3 and ev[0].match == "exact"
    assert ev[0].excerpt and ev[0].page == 3


@pytest.mark.parametrize("ref,a,b", [("U1", "1", "6"), ("U1", "4", "5"), ("U27", "2", "7"), ("U43", "1", "2")])
def test_swapped_pins_never_pass(m, ref, a, b):
    assert check_part(DESIGN_SOURCE, m, ref)[0] == "PASS"
    st, msg, ev, d = check_part(DESIGN_SOURCE, swapped(m, ref, a, b), ref)
    assert st == "NEEDS-REVIEW" and len(d["missing"]) == 2


def test_u2_u4_swap_is_detected_not_passed(m):
    for ref in ("U2", "U4"):
        st, _, _, d = check_part(DESIGN_SOURCE, swapped(m, ref, "1", "4"), ref)  # UVEN <-> TIMER
        assert st != "PASS" and {"1 TIMER", "4 UVEN"} <= set(d["missing"])


def test_q3_q6_package_mismatch_never_passes(m):
    for ref in ("Q3", "Q6"):
        st, msg, _, d = check_part(DESIGN_SOURCE, m, ref)
        assert st == "NEEDS-REVIEW" and not d.get("package_on_page")
        assert "TO263-2" in msg and "263-3" in msg  # footprint TO-263-2 vs datasheet PG-TO 263-3


@pytest.mark.parametrize("ref,reason", [("U32", "does not name the footprint's package"), ("U37", "no searchable text"),
                                         ("U38", "series-level"), ("U11", "multi-page")])
def test_missing_image_only_series_and_large_parts_need_review(m, ref, reason):
    st, msg, _, _ = check_part(DESIGN_SOURCE, m, ref)
    assert st == "NEEDS-REVIEW" and reason in msg


def test_row_matching_ignores_drawing_lines():
    assert find_pair(["  VCAP 1 6 ANODE"], "6", "ANODE") is None       # pinout drawing: two pins per line
    assert find_pair(["  6   ANODE   I   Anode of the diode"], "6", "ANODE")
    assert find_pair(["  UVEN 1 I A low input"], "1", "UVEN")
    assert find_pair(["The pin 1 VCAP"], "1", "VCAP") is None          # mid-sentence: not a row
    assert find_pair(["  1  Gate"], "1", "G")                          # discrete synonym


def test_package_parsing_and_matching():
    assert package_of("Package_TO_SOT_SMD:SOT-23-6") == ("SOT23", 6)
    assert package_of("Package_SO:TSSOP-14_4.4x5mm_P0.65mm") == ("TSSOP", 14)
    assert package_of("Package_TO_SOT_SMD:TO-263-2") == ("TO263", 2)
    assert package_on_page("DBV Package 6-Pin SOT-23 Top View", ("SOT23", 6))
    assert not package_on_page("DDF Package 8-Pin SOT-23 Top View", ("SOT23", 6))
    assert package_on_page("IPB033N10N5LF PG-TO 263-3 033N10LF", ("TO263", 3))
    assert not package_on_page("IPB033N10N5LF PG-TO 263-3 033N10LF", ("TO263", 2))


def test_rule_maps_only_pure_pinout_checks(m):
    ref = json.load(open(os.path.join(DESIGN_SOURCE, "docs/schematic-reference/schematic-reference.json")))
    res = engine.run(Context(model=m, ref=ref, run_id="verify-t", root=DESIGN_SOURCE), engine.load_rules(only={"datasheet_pins"}))
    decided = {c for r in res for c in r.check_ids}
    assert decided == {"PWR-01", "PWR-04", "DRV-01", "DRV-08", "FAN-04", "INP-04", "CAN-01", "TMP-05"}
    assert next(r for r in res if "U43" in r.refs).check_ids == []  # CM5-07/08 stay human
    assert all(r.status != "PASS" or any(e.label == "DATASHEET-CITED" and e.page for e in r.evidence) for r in res)
