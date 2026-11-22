"""Verification run: results stored, mapped checks rolled up, one finding per failing subject (re-run updates, gone -> FIXED)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import auth, verify
from app.core.models import Check, Finding, RuleResult, ToolRun
from app.rules.engine import Result


def test_check_status_worst_wins_and_needs_every_mapped_rule():
    p = Result("a", "PASS", "", check_ids=["X-1"])
    f = Result("b", "FAIL", "", check_ids=["X-1"])
    st = lambda spec, res: verify.check_status("X-1", spec, res)[0]
    assert st({"rules": ["a", "b"]}, [p, f]) == "FAIL"
    assert st({"rules": ["a"]}, [p]) == "PASS"
    assert st({"rules": ["a", "b"]}, [p]) == "NEEDS-REVIEW"  # rule b produced nothing for it
    assert st({"rules": ["a"]}, []) == "NEEDS-REVIEW"


def test_clause_coverage_all_statements_must_be_covered_and_pass():
    p = Result("a", "PASS", "", check_ids=["X-1"], refs=["U7"])
    q = Result("a", "NEEDS-REVIEW", "", check_ids=["X-1"], refs=["U8"])
    spec = {"rules": ["a"], "statements": [{"text": "12 V", "rules": ["a"], "refs": ["U7"]},
                                           {"text": "400 kHz", "note": "no calculator"}]}
    status, cov = verify.check_status("X-1", spec, [p, q])
    assert status == "NEEDS-REVIEW" and (cov["covered"], cov["total"]) == (1, 2) and cov["uncovered"] == ["400 kHz"]
    spec["statements"].pop()
    assert verify.check_status("X-1", spec, [p, q])[0] == "PASS"  # U8's result belongs to no statement here
    spec["statements"].append({"text": "5 V", "rules": ["a"], "refs": ["U8"]})
    assert verify.check_status("X-1", spec, [p, q]) [0] == "NEEDS-REVIEW"
    human = verify.check_status("H-1", {}, [], "First thing. Second thing; confirm.")[1]
    assert (human["covered"], human["total"]) == (0, 2)


def test_board_level_fingerprints_differ():
    a, b = Result("erc_attention", "FAIL", "ERC pin_not_driven: 3"), Result("erc_attention", "FAIL", "ERC power_pin_not_driven: 1")
    assert a.fingerprint != b.fingerprint


@pytest.fixture(scope="module")
def verified(ingested):
    from app.core.db import session
    with session() as s:  # one stale rule finding (must become FIXED) and one FIXED that fails again (must reopen)
        s.merge(Finding(id="R-stale", source="rule", title="gone", severity="high", verdict="FAIL", status="OPEN"))
        reopen = verify.finding_id("track_current|F13,J55|USBA1_VBUS")
        s.merge(Finding(id=reopen, source="rule", title="old", severity="high", verdict="FAIL", status="FIXED"))
    first = verify.run(user="test-verify")
    yield first, verify.run(user="system"), reopen  # a non-test user, so the run shows in the feed
    from sqlalchemy import delete, update
    from app.rules.engine import load_checks_map
    with session() as s:  # leave the shared test DB as ingest left it (other modules count findings and statuses)
        s.execute(delete(Finding).where(Finding.source == "rule"))
        auto = [cid for cid, c in load_checks_map().items() if c["method"] == "rules"]
        s.execute(update(Check).where(Check.id.in_(auto)).values(status="NEEDS-REVIEW"))


def test_verify_stores_results_rolls_up_and_keeps_findings(verified, db):
    first, second, reopen = verified
    r = db.get(ToolRun, second)
    assert r.status == "done" and r.summary["results"] == db.scalar(select(func.count()).select_from(RuleResult).where(RuleResult.run_id == second))
    assert r.summary["checks"]["MCU-07"] == "PASS" and db.get(Check, "MCU-07").status == "PASS"
    assert r.summary["checks"]["PWR-05"] == "NEEDS-REVIEW"  # VPROG condition not met; dissipation statement uncovered
    assert r.summary["coverage"]["PWR-05"]["covered"] == 1 and r.summary["coverage"]["PWR-05"]["total"] == 2
    assert db.get(Check, "PWR-02").status == "NEEDS-REVIEW"  # human check: untouched
    assert all(x.evidence for x in db.scalars(select(RuleResult).where(RuleResult.run_id == second, RuleResult.status == "PASS")))
    rule = db.scalars(select(Finding).where(Finding.source == "rule", Finding.status != "FIXED")).all()
    assert len(rule) == r.summary["findings"] > 0 and all(f.verdict == "FAIL" and f.evidence for f in rule)
    assert db.get(Finding, "R-stale").status == "FIXED" and db.get(Finding, reopen).status == "OPEN"
    assert r.summary["fixed"] == 0  # the second run found nothing new to fix: re-runs update, never duplicate


def test_feed_collapses_rule_findings_under_the_verify_run(verified):
    from app.api import app
    from app.core.db import session
    with session() as s:
        auth.set_password(s, "prof", "a long enough password")
    with TestClient(app, base_url="https://testserver") as c:
        c.post("/api/login", json={"name": "prof", "password": "a long enough password"}, headers={"cf-connecting-ip": "192.0.2.60"})
        feed = c.get("/api/feed").json()
        assert c.post("/api/runs/verify").status_code == 200
    run = next(i for i in feed if i["kind"] == "tool_run" and i["id"] == verified[1])
    assert run["title"].startswith("VERIFY:") and run["verdict"] == "FAIL" and run["evidence"][0]["run_id"] == verified[1]
    rule = [i for i in feed if i.get("source") == "rule"]
    assert rule and all(i["group"] == "rule" for i in rule)


def test_reports_pdf_sections_and_api(verified):
    import os
    import subprocess
    from app import report
    from app.core.db import session
    from app.core.models import Report
    with session() as s:
        rid = verified[1]
        auto = s.scalar(select(Report).where(Report.kind == "verify", Report.scope == rid))
        assert auto is not None and s.get(ToolRun, rid).summary["report"] == auto.id  # one report per verification run
        board = report.create(s, "board", user="test-verify")
        check = report.create(s, "check", "PWR-05", user="test-verify")
        with pytest.raises(ValueError):
            report.create(s, "check", "NOPE-1")
    html = open(report.path(board, "html"), encoding="utf-8").read()
    for section in ("Inputs", "Method", "Checks (111)", "Recommended fixes", "Assumptions and estimates", "All rule results",
                    "PASS spot-check list", "mainboard.kicad_pcb", "Board snapshot"):
        assert section in html, section
    pages = subprocess.run(["pdfinfo", report.path(board, "pdf")], capture_output=True, text=True).stdout
    assert int(pages.split("Pages:")[1].split()[0]) > 1
    chk = open(report.path(check, "html"), encoding="utf-8").read()
    assert "Check PWR-05" in chk and "Checks (1)" in chk and "hotswap_current_limit" in chk
    from app.api import app
    with TestClient(app, base_url="https://testserver") as c:
        assert c.get(f"/api/reports/{board}/pdf").status_code == 401
        c.post("/api/login", json={"name": "prof", "password": "a long enough password"}, headers={"cf-connecting-ip": "192.0.2.61"})
        r = c.get(f"/api/reports/{board}/pdf")
        assert r.status_code == 200 and r.content[:4] == b"%PDF"
        assert c.get("/api/reports/..%2F..%2Fetc/pdf").status_code == 404
        assert any(x["id"] == check for x in c.get("/api/reports", params={"kind": "check"}).json())
        assert c.post("/api/reports", json={"kind": "nope"}).status_code == 422


def test_get_check_shows_rule_results_after_verify(verified):
    from app import services
    from app.core.db import session
    with session() as s:
        env = services.get_check(s, "PWR-05", record=False)
    assert env.data["method"] == "rules" and env.data["rule_results"][0]["rule"] == "hotswap_current_limit"
    assert "automated by rules" in env.explain_to_user and env.evidence
