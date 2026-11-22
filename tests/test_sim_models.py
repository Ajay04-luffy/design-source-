"""Model library and validation: every model reproduces one cited datasheet figure before a check may use it."""
import copy

import pytest

from app.core.evidence import Evidence
from app.rules import engine
from app.rules.engine import Result
from app.sim import models, runner, validate

EV = Evidence(label="TOOL-VERIFIED", tool="sim", run_id="sim-x", excerpt="x")


def vendor(mid):
    text, why = models.model_text(mid)
    if text is None:
        pytest.skip(why)  # fresh clone: vendor files come from scripts/fetch-models.sh on the host


def test_runner_reads_measurements_from_a_divider():
    r = runner.run("* divider\nV1 a 0 10\nR1 a b 3k\nR2 b 0 1k\n.op\n.control\nrun\nlet vb = v(b)\nprint vb\n.endc\n.end\n")
    assert r["ok"] and r["meas"]["vb"] == pytest.approx(2.5, rel=1e-6)


def test_behavioral_fet_validates_on_a_point_it_was_not_fitted_to(ingested):
    from app.core.db import session
    from app.core.models import ToolRun
    rids = validate.validate("BSC070N10NS5", user="test-sim")
    with session() as s:
        sm = {s.get(ToolRun, r).summary["figure_id"]: s.get(ToolRun, r).summary for r in rids}
        assert sm["rds_6v"]["ok"] and 7.6 * 0.75 <= sm["rds_6v"]["measured"] <= 10.2 and sm["rds_6v"]["cite"]["page"] == 4
        assert sm["gate_charge"]["ok"] and sm["gate_charge"]["measured"] == pytest.approx(30, rel=0.1)  # cited Qg 30 nC
        assert models.describe(s, "BSC070N10NS5")["validated"]


def test_a_wrong_parameter_fails_validation_and_a_changed_model_is_unvalidated(ingested):
    from app.core.db import session
    from app.core.models import ToolRun
    bad = copy.deepcopy(models.model_map()["BSC070N10NS5"])
    bad["params"]["rds10"]["value"] = 20e-3  # three times the datasheet value
    rids = validate.validate("BSC070N10NS5", user="test-sim", spec_override=bad)
    with session() as s:
        assert {s.get(ToolRun, r).summary["figure_id"]: s.get(ToolRun, r).summary["ok"] for r in rids}["rds_6v"] is False
        assert models.validation(s, "BSC070N10NS5") is None  # the latest run of this model failed: not validated
    validate.validate("BSC070N10NS5", user="test-sim")  # restore a passing validation for the real parameters


def test_engine_blocks_a_pass_from_an_unvalidated_model():
    r = engine.guard(Result("x", "PASS", "ok", evidence=[EV], detail={"models": [{"id": "M1", "validated": False}]}))
    assert r.status == "NEEDS-REVIEW" and "model not validated: M1" in r.message
    assert engine.guard(Result("x", "PASS", "ok", evidence=[EV], detail={"models": [{"id": "M1", "validated": True}]})).status == "PASS"


def test_encrypted_vendor_model_is_refused(tmp_path, monkeypatch):
    import os
    monkeypatch.setattr(models, "DATA_DIR", str(tmp_path))
    os.makedirs(tmp_path / "models" / "TPS2493")
    (tmp_path / "models" / "TPS2493" / "model.lib").write_text(".SUBCKT X A B\n$CDNENCSTART\nabc\n")
    text, why = models.model_text("TPS2493")
    assert text is None and "encrypted" in why


@pytest.mark.parametrize("mid", ["TPS2493", "UCC27524"])
def test_vendor_models_reproduce_their_cited_figure(ingested, mid):
    from app.core.db import session
    from app.core.models import ToolRun
    vendor(mid)
    for rid in validate.validate(mid, user="test-sim"):
        with session() as s:
            sm = s.get(ToolRun, rid).summary
        lo, hi = sm["accept"]
        assert sm["ok"] and lo <= sm["measured"] <= hi, sm


@pytest.mark.slow
def test_tps54560_reproduces_its_reference_voltage(ingested):  # a switching transient: about a minute
    test_vendor_models_reproduce_their_cited_figure(ingested, "TPS54560")
