"""Scenario specs: validation, the draft -> confirmed -> run flow, and judged results on the real board."""
import copy

import pytest

from app.services import NotFound
from app.sim import service
from app.sim.execute import execute

VREF_CITE = {"file": "docs/datasheets/U7_TPS54560DDAR_C31966.pdf", "page": 5, "match": "exact",
             "excerpt": "Voltage reference 0.792 0.8 0.808 V"}
SPEC = {
    "name": "U7 feedback divider at 12 V",
    "refs": ["R49", "R50"],
    "bindings": {"+12V": "V 12", "B12_FB": "open"},
    "analysis": "op",
    "measurements": [{"name": "vfb", "fn": "final", "probe": {"v": "B12_FB"}}],
    "criteria": [{"measurement": "vfb", "min": 0.792, "max": 0.808, "source": {"kind": "cite", "cite": VREF_CITE}}],
    "check_ids": ["PWR-21"],
}


def test_spec_validation_names_the_problem():
    bad = copy.deepcopy(SPEC)
    bad["criteria"][0]["measurement"] = "nope"
    with pytest.raises(NotFound, match="unknown measurements"):
        service.parse(bad)
    bad = copy.deepcopy(SPEC)
    bad["criteria"][0]["source"] = {"kind": "cite", "cite": {"file": "x.pdf"}}
    with pytest.raises(NotFound, match="excerpt"):
        service.parse(bad)


def test_preflight_refuses_unbound_boundary_nets(db):
    bad = copy.deepcopy(SPEC)
    del bad["bindings"]["B12_FB"]
    with pytest.raises(NotFound, match="B12_FB"):
        service.create(db, bad, "test-sim")


def run_now(db, spec, user="test-sim"):
    """Create, confirm with the shown hash, then execute in-process (the worker does the same)."""
    from app.core.models import ToolRun
    env = service.create(db, spec, user)
    sid, h = env.data["id"], env.data["spec_hash"]
    db.commit()
    with pytest.raises(ValueError, match="not confirmed"):
        execute(sid, user=user)
    service.confirm(db, sid, h, user)
    db.commit()
    rid = execute(sid, user=user)
    db.expire_all()
    return sid, db.get(ToolRun, rid)


def test_confirm_needs_the_current_hash_and_an_edit_resets_to_draft(db):
    env = service.create(db, SPEC, "test-sim")
    sid, h = env.data["id"], env.data["spec_hash"]
    with pytest.raises(NotFound, match="changed"):
        service.confirm(db, sid, "0000000000000000", "test-sim")
    service.confirm(db, sid, h, "test-sim")
    edited = copy.deepcopy(SPEC)
    edited["bindings"]["+12V"] = "V 11"
    env2 = service.update(db, sid, edited, "test-sim")
    assert env2.data["state"] == "draft" and env2.data["spec_hash"] != h


def test_cited_limit_passes_on_the_real_divider(db):
    sid, r = run_now(db, SPEC)
    assert r.status == "done" and r.summary["verdict"] == "PASS"
    assert r.summary["measurements"]["vfb"]["nominal"] == pytest.approx(0.8, rel=1e-4)
    c = r.summary["criteria"][0]
    assert {e["label"] for e in c["evidence"]} == {"TOOL-VERIFIED", "DATASHEET-CITED"} and c["margin"] > 0
    assert service.result(db, sid).verdict == "PASS"


def test_monte_carlo_with_default_tolerances_is_an_estimate(db):
    spec = copy.deepcopy(SPEC)
    spec["variation"] = {"monte_carlo": 8, "seed": 3}
    _, r = run_now(db, spec)
    c = r.summary["criteria"][0]
    assert len(r.summary["variants"]) == 9 and any("tolerance ±1%" in e for e in c["estimates"])
    assert c["status"] == "NEEDS-REVIEW" and "estimate" in c["message"]  # 1 % margin on an estimate: not a pass


def test_uncited_and_pending_target_limits_never_pass(db):
    from app.core.models import ReviewAction
    spec = copy.deepcopy(SPEC)
    spec["criteria"][0]["source"] = {"kind": "uncited", "why": "no limit in any document"}
    _, r = run_now(db, spec)
    assert r.summary["criteria"][0]["status"] == "NEEDS-REVIEW" and "not cited" in r.summary["criteria"][0]["message"]
    spec["criteria"][0]["source"] = {"kind": "target", "target": "buck_output_ripple"}
    _, r = run_now(db, spec)
    assert "pending reviewer approval" in r.summary["criteria"][0]["message"]
    db.add(ReviewAction(target="design_target:buck_output_ripple", user="harsha", action="accept"))
    db.commit()
    _, r = run_now(db, spec)
    assert r.summary["criteria"][0]["status"] == "PASS" and "approved by harsha" in r.summary["criteria"][0]["detail"]["approved_target"]
    db.query(ReviewAction).filter(ReviewAction.target == "design_target:buck_output_ripple").delete()
    db.commit()


def test_every_design_target_has_a_limit_and_a_reason():
    from app.sim import targets
    ts = targets.load()
    assert ts and all(t.get("limit") and len(t.get("reason", "")) > 20 for t in ts.values())


def test_expression_probe_and_model_override(db):
    spec = copy.deepcopy(SPEC)
    spec["probes"] = [{"expr": "v(B12_FB) * 2", "name": "twice"}]
    spec["measurements"].append({"name": "twice", "fn": "final", "probe": {"expr": "v(B12_FB) * 2", "name": "twice"}})
    _, r = run_now(db, spec)
    assert r.summary["measurements"]["twice"]["nominal"] == pytest.approx(1.6, rel=1e-4)
    with pytest.raises(Exception):  # an override naming an unknown model is refused before anything runs
        bad = copy.deepcopy(SPEC)
        bad["refs"].append("U2")
        bad["models"] = {"U2": "NOPE"}
        service.create(db, bad, "test-sim")

