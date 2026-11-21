from app import kicad_runs
from app.core.models import ToolRun


def test_summarize_groups_and_flags_cap():
    rep = {"ignored_checks": [], "violations": [{"type": "t", "severity": "warning", "description": "d",
                                                 "items": [{"description": "x"}]}] * 199,
           "unconnected_items": [], "schematic_parity": []}
    s = kicad_runs.summarize("drc", rep)
    assert s["violations"]["by_type"]["t"]["count"] == 199 and s["violations"]["by_type"]["t"]["capped"]
    assert s["unconnected"]["total"] == 0


def test_erc_all_checks(ingested, db):
    r = db.get(ToolRun, kicad_runs.run("erc"))
    assert r.status == "done" and r.summary["ignored_checks"] == []
    bt = r.summary["violations"]["by_type"]
    assert r.summary["violations"]["total"] == 336
    assert bt["single_global_label"]["count"] == 280 and bt["lib_symbol_mismatch"]["count"] == 4


def test_drc_all_checks(ingested, db):
    r = db.get(ToolRun, kicad_runs.run("drc"))
    assert r.status == "done" and r.summary["ignored_checks"] == []
    assert r.summary["unconnected"]["total"] == 16 and r.summary["parity"]["total"] == 341
    bt = r.summary["violations"]["by_type"]
    assert "Footprint BZ1" in bt["lib_footprint_mismatch"]["examples"][0]
    assert bt["footprint_type_mismatch"]["count"] == 4
    assert bt["track_dangling"]["capped"]
