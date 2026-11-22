"""Web API: session login + rate limit, auth on every route, feed, review actions, file serving."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import auth
from app.core.models import AuditLog, AuthFailure, ReviewAction


@pytest.fixture(scope="module")
def client(ingested):
    from app.api import app
    from app.core.db import session
    with session() as s:
        auth.set_password(s, "prof", "a long enough password")
    with TestClient(app, base_url="https://testserver") as c:  # the session cookie is HTTPS-only in production
        yield c


def login(c, pw="a long enough password", ip="192.0.2.50"):
    return c.post("/api/login", json={"name": "prof", "password": pw}, headers={"cf-connecting-ip": ip})


def test_everything_needs_login(client):
    client.post("/api/logout")
    for path in ("/api/me", "/api/overview", "/api/blocks", "/api/feed", "/api/search?q=U10",
                 "/api/files/sch/power.kicad_sch", "/api/files/pcb/mainboard.kicad_pcb", "/api/parts/U10",
                 "/api/help/connector", "/api/design", "/api/does-not-exist", "/api/files/sch/..%2F.env"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/runs/erc").status_code == 401 and client.post("/api/review/finding:KO-03", json={}).status_code == 401
    assert client.get("/api/health").json() == {"ok": True}


def test_login_and_rate_limit(client):
    from app.core.db import session
    for _ in range(10):
        assert login(client, "wrong", ip="192.0.2.99").status_code == 401
    r = login(client, ip="192.0.2.99")  # even the right password is refused while blocked
    assert r.status_code == 429 and "try again in" in r.json()["detail"] and r.headers["retry-after"]
    assert login(client, ip="192.0.2.50").status_code == 200  # other IP unaffected
    assert client.get("/api/me").json() == {"user": "prof", "role": "reviewer"}
    with session() as s:
        s.execute(delete(AuthFailure))


def test_blocks_and_overview(client):
    login(client)
    blocks = client.get("/api/blocks").json()
    assert len(blocks) == 12 and {b["key"] for b in blocks} >= {"power", "cm5", "drv"}
    pill = {b["key"]: b["pill"] for b in blocks}
    assert pill["drvpwr"] == "1 failing finding"      # KO-15 on U13
    assert pill["power"] == "1 failing finding"       # KO-15 on U7-U9; KO-01 (board-level) not counted
    assert pill["mcu"] == "9 checks to review"        # KO-01's open link at U11 is shown once, board-wide
    assert pill["cm5"] == "1 of 12 checks blocked"    # CM5-12 needs the stackup
    assert client.get("/api/overview").json()["data"]["counts"]["parts"] == 1179


def test_locate_finding_links(client):
    login(client)
    loc = client.get("/api/locate", params={"finding": "KO-16"}).json()
    assert len(loc["points"]) == 16 and loc["refs"] == [] and loc["pads"] == []
    loc = client.get("/api/locate", params={"finding": "KO-03"}).json()  # bare link: the finding's own parts and nets
    assert {r["ref"] for r in loc["refs"]} >= {"J57", "F16"} and any(p["net"] == "CM5_3V3" for p in loc["pads"])
    assert client.get("/api/locate", params={"refs": "U10", "finding": "KO-03"}).json()["refs"][0]["ref"] == "U10"


def test_unknown_route_is_404_once_logged_in(client):
    login(client)
    assert client.get("/api/design").status_code == 404


def test_search_and_locate(client):
    login(client)
    r = client.get("/api/search", params={"q": "U10"}).json()
    assert r["parts"][0]["ref"] == "U10"
    assert any(c["id"] == "CM5-09" for c in client.get("/api/search", params={"q": "CM5-09"}).json()["checks"])
    loc = client.get("/api/locate", params={"refs": "J57", "nets": "CM5_3V3"}).json()
    assert loc["refs"][0]["sheet"] == "cm5.kicad_sch"
    assert {(p["ref"], p["pin"]) for p in loc["pads"]} >= {("J57", "84"), ("J57", "86")}


def test_files_only_kicad_sources(client):
    login(client)
    assert client.get("/api/files/sch/power.kicad_sch").text.startswith("(kicad_sch")
    assert client.get("/api/files/pcb/mainboard.kicad_pcb").status_code == 200
    for bad in ("/api/files/sch/mainboard.kicad_pro", "/api/files/sch/..%2F..%2Fpartlist.json",
                "/api/files/pdf/U10.pdf", "/api/files/sch/nope.kicad_sch"):
        assert client.get(bad).status_code == 404, bad


def test_feed_review_and_run_check(client):
    from app.core.db import session
    login(client)
    feed = client.get("/api/feed").json()
    ko3 = next(i for i in feed if i["id"] == "KO-03")
    assert ko3["evidence"][0]["page"] == 20 and ko3["reviews"] == []
    assert client.post("/api/review/finding:KO-03", json={"action": "comment", "comment": "check CM5 p.20"}).status_code == 200
    assert client.post("/api/review/finding:KO-03", json={"action": "comment"}).status_code == 422
    assert client.post("/api/review/finding:NOPE", json={"action": "accept"}).status_code == 404
    assert client.post("/api/checks/PWR-04/run").json()["verdict"] == "NEEDS-REVIEW"
    feed = client.get("/api/feed").json()
    assert next(i for i in feed if i["id"] == "KO-03")["reviews"][0]["comment"] == "check CM5 p.20"
    assert any(i["kind"] == "check_result" and i["id"] == "PWR-04" and i["user"] == "prof" for i in feed)
    with session() as s:
        s.add(AuditLog(user="prof", tool="get_net", args={"name": "+3V3"}, verdict="INFO"))
    assert all(i["kind"] != "lookup" for i in client.get("/api/feed").json())
    assert any(i["kind"] == "lookup" and "get_net" in i["title"] for i in client.get("/api/feed", params={"lookups": True}).json())
    with session() as s:
        s.execute(delete(ReviewAction))


def test_feed_collapses_reruns(client):  # 6
    from datetime import datetime, timedelta, timezone
    from app.core.db import session
    from app.core.models import CheckResult, ToolRun
    login(client)
    client.post("/api/checks/PWR-01/run")
    client.post("/api/checks/PWR-01/run")
    now = datetime.now(timezone.utc)
    with session() as s:
        for i, rid in enumerate(("drc-a", "drc-b")):
            s.add(ToolRun(id=rid, kind="drc", args=[], status="done", finished_at=now + timedelta(seconds=i),
                          summary={"note": "old format"}))
    feed = client.get("/api/feed").json()
    pwr = [i for i in feed if i["kind"] == "check_result" and i["id"] == "PWR-01"]
    drc = [i for i in feed if i["kind"] == "tool_run" and i["id"].startswith("drc-")]
    assert len(pwr) == 1 and pwr[0]["runs"] == 2
    with session() as s:  # other modules may have added finished DRC runs to the shared test DB
        done = s.query(ToolRun).filter(ToolRun.kind == "drc", ToolRun.status == "done").count()
    assert [i["id"] for i in drc] == ["drc-b"] and drc[0]["runs"] == done >= 2
    with session() as s:
        s.execute(delete(CheckResult))
        s.execute(delete(ToolRun).where(ToolRun.id.in_(["drc-a", "drc-b"])))


def test_feed_hides_test_users(client):
    from app.core.db import session
    from app.core.models import CheckResult, ToolRun
    login(client)
    with session() as s:
        s.add(CheckResult(check_id="PWR-02", verdict="NEEDS-REVIEW", summary="t", evidence=[], user="test-inspector", via="mcp"))
        s.add(ToolRun(id="erc-testuser", kind="erc", args=[], status="done", user="test-e2e", summary={}))
        s.add(AuditLog(user="test-inspector", tool="get_net", args={}, verdict="INFO"))
        s.add(AuditLog(user="local", tool="get_net", args={}, verdict="INFO"))
    feed = client.get("/api/feed", params={"lookups": True}).json()
    assert not [i for i in feed if (i.get("user") or "").startswith("test-") or i.get("user") == "local"]
    with session() as s:
        s.execute(delete(CheckResult).where(CheckResult.user == "test-inspector"))
        s.execute(delete(ToolRun).where(ToolRun.id == "erc-testuser"))
        s.execute(delete(AuditLog).where(AuditLog.user.in_(["test-inspector", "local"])))


def test_notes_are_comment_only(client):
    login(client)
    feed = client.get("/api/feed").json()
    notes = [i for i in feed if i["kind"] == "note"]
    assert len(notes) == 4 and all(i["severity"] == "info" for i in notes)
    target = notes[0]["target"]
    assert client.post(f"/api/review/{target}", json={"action": "accept"}).status_code == 422
    assert client.post(f"/api/review/{target}", json={"action": "comment", "comment": "ok"}).status_code == 200
    ko1 = next(i for i in feed if i["id"] == "KO-01")
    assert ko1["kind"] == "finding" and ko1["scope"] == "board"


def test_run_jobs_dedupe(client):
    login(client)
    first = client.post("/api/runs/erc").json()
    second = client.post("/api/runs/erc").json()
    assert first["queued"] and not second["queued"]
    assert client.post("/api/runs/spice").status_code == 404


def test_design_targets_only_the_reviewer_approves(client, monkeypatch):
    from app import api
    from app.core.db import session
    login(client)
    t = client.get("/api/targets").json()
    assert {x["id"] for x in t["targets"]} >= {"buck_phase_margin", "vmot_window"} and t["can_approve"] is False
    assert client.post("/api/targets/buck_phase_margin", json={"action": "accept"}).status_code == 403
    monkeypatch.setattr(api, "TARGET_APPROVERS", {"prof"})
    assert client.post("/api/targets/nope", json={"action": "accept"}).status_code == 404
    assert client.post("/api/targets/buck_phase_margin", json={"action": "accept", "comment": "ok"}).status_code == 200
    t = {x["id"]: x for x in client.get("/api/targets").json()["targets"]}
    assert t["buck_phase_margin"]["decision"]["user"] == "prof" and t["buck_phase_margin"]["history"][-1]["comment"] == "ok"
    with session() as s:
        s.execute(delete(ReviewAction).where(ReviewAction.target.like("design_target:%")))


def test_scenario_screen_api_edit_makes_a_new_draft(client):
    from app.core.db import session
    from app.core.models import Job
    from app.sim import service
    login(client)
    spec = {"name": "U7 feedback divider at 12 V", "refs": ["R49", "R50"], "bindings": {"+12V": "V 12", "B12_FB": "open"},
            "analysis": "op", "measurements": [{"name": "vfb", "fn": "final", "probe": {"v": "B12_FB"}}]}
    with session() as s:
        sid = service.create(s, spec, "prof").data["id"]
    v = client.get(f"/api/scenarios/{sid}").json()
    assert v["state"] == "draft" and v["run"] is None
    spec["bindings"]["+12V"] = "V 11"
    edited = client.put(f"/api/scenarios/{sid}", json={"spec": spec}).json()
    assert edited["spec_hash"] != v["spec_hash"]
    assert client.post(f"/api/scenarios/{sid}/run", json={"spec_hash": v["spec_hash"]}).status_code == 422  # stale hash
    job = client.post(f"/api/scenarios/{sid}/run", json={"spec_hash": edited["spec_hash"]}).json()["job"]
    with session() as s:
        s.execute(delete(Job).where(Job.id == job))
    assert client.get("/api/scenarios/999999").status_code == 404


def test_templates_build_drafts_and_list(client):
    """Every available template builds a valid draft from the board; the ideal-diode one says why it can't."""
    c = client
    login(c)
    ts = c.get("/api/sim-templates").json()
    assert any(t["id"] == "ideal_diode" and not t["available"] and "LM74700" in t["why"] for t in ts)
    for t in [t for t in ts if t["available"]]:
        r = c.post("/api/scenarios", json={"template": t["id"]})
        assert r.status_code == 200, (t["id"], r.text)
        assert r.json()["state"] == "draft"
    assert c.post("/api/scenarios", json={"template": "ideal_diode"}).status_code == 422
    assert c.get("/api/scenarios?check=PWR-16").status_code == 200
