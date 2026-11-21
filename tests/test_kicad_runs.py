from app import kicad_runs
from app.core.models import ToolRun


import pytest


def v(t, desc, top=None):
    return {"type": t, "severity": "warning", "description": top or t, "items": [{"description": desc}]}


def test_summarize_groups_and_flags_cap():
    rep = {"ignored_checks": [], "violations": [v("track_dangling", "Track [GND]")] * 199,
           "unconnected_items": [], "schematic_parity": []}
    s = kicad_runs.summarize("drc", rep)
    t = s["violations"]["by_type"]["track_dangling"]
    assert t["count"] == 199 and t["capped"] and t["benign"] == 199 and s["needs_attention"] == 0


CTX = {"pins": {"V3IN": 5, "LONELY": 1}, "cls": {"+24V_HTR": "HighCurrent", "TMC_SCK": "Default"}}


@pytest.mark.parametrize("group,item,benign", [
    ("violations", v("single_global_label", "Global Label 'V3IN'"), True),
    ("violations", v("single_global_label", "Global Label 'LONELY'"), False),
    ("violations", v("via_dangling", "Via [+3V3] on F.Cu - B.Cu"), True),
    ("violations", v("silk_overlap", "Reference field of D34"), True),
    ("violations", v("track_not_centered_on_via", "Track [TMC_SCK] on F.Cu"), True),
    ("violations", v("track_not_centered_on_via", "Track [+24V_HTR] on F.Cu"), False),
    ("violations", v("lib_footprint_mismatch", "Footprint BZ1"), False),
    ("violations", v("footprint_type_mismatch", "Footprint U7"), False),
    ("violations", v("lib_symbol_mismatch", "Symbol U6 [LM393]"), False),
    ("unconnected", v("unconnected_items", "Pad 2 [+5V] of D78"), False),
    ("parity", v("net_conflict", "Pad 8 of U2", "Pad missing net given by schematic (unconnected-(U2-~{PG}-Pad8))"), True),
    ("parity", v("net_conflict", "Pad 3 of U10", "Pad net (+5V) doesn't match net given by schematic (V3IN)"), False),
    ("parity", v("extra_footprint", "Footprint H6"), True),
    ("parity", v("extra_footprint", "Footprint U99"), False),
    ("parity", v("footprint_symbol_mismatch", "Footprint TP1", "'Exclude from bill of materials' settings differ"), True),
    ("parity", v("footprint_symbol_field_mismatch", "Footprint Q1"), True),
    ("violations", v("some_new_check", "x"), False),  # unknown types are never assumed benign
])
def test_classification(group, item, benign):
    assert kicad_runs.classify(group, item, CTX)[0] is benign


def test_erc_both_variants(ingested, db):
    r = db.get(ToolRun, kicad_runs.run("erc"))
    sm = r.summary
    assert r.status == "done" and sm["all_checks"]["ignored_checks"] == []
    assert sm["project"]["total"] == 4 and sm["project"]["needs_attention"] == 4
    bt = sm["all_checks"]["violations"]["by_type"]
    assert sm["all_checks"]["total"] == 336 and sm["needs_attention"] == 4
    assert bt["single_global_label"]["count"] == 280 and bt["single_global_label"]["benign"] == 280
    assert bt["lib_symbol_mismatch"]["attention"] == 4


def test_drc_both_variants(ingested, db):
    r = db.get(ToolRun, kicad_runs.run("drc"))
    sm, a = r.summary, r.summary["all_checks"]
    assert r.status == "done" and a["ignored_checks"] == []
    assert sm["project"]["total"] == 585 and sm["project"]["needs_attention"] == 16  # only the open links
    assert a["unconnected"]["total"] == 16 and a["parity"]["total"] == 341 and a["parity"]["needs_attention"] == 0
    bt = a["violations"]["by_type"]
    assert "Footprint BZ1" in bt["lib_footprint_mismatch"]["examples"][0]
    assert bt["footprint_type_mismatch"]["attention"] == 4
    assert bt["track_dangling"]["capped"] and bt["track_dangling"]["attention"] == 0
    assert bt["track_not_centered_on_via"]["attention"] == 23
    assert sm["needs_attention"] == 44 and sm["total"] == 1179


def test_run_verdict_fail_only_for_errors():
    from app.services import run_verdict
    def sm(*types):  # types: (severity, attention)
        return {"all_checks": {"violations": {"by_type": {f"t{i}": {"severity": sev, "attention": a}
                                                          for i, (sev, a) in enumerate(types)}}}}
    assert run_verdict(sm(("error", 16), ("warning", 3))) == "FAIL"        # e.g. unconnected items
    assert run_verdict(sm(("warning", 4), ("warning", 0))) == "NEEDS-REVIEW"  # e.g. ERC lib_symbol_mismatch only
    assert run_verdict(sm(("error", 0), ("warning", 0))) == "PASS"
    assert run_verdict({"note": "old format"}) == "INFO"
