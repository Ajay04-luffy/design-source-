"""Roles (owner / reviewer / layout), the Layout feed filter, and `design refresh` (new/fixed marks per version)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import auth
from app.core.models import Finding, ReviewAction, ToolRun, WebUser

PW = "a long enough password"


@pytest.fixture(scope="module")
def client(ingested):
    from app.api import app
    from app.core.db import session
    with session() as s:
        auth.set_password(s, "anoop-t", PW, "layout")
        auth.set_password(s, "harsha-t", PW, "reviewer")
    with TestClient(app, base_url="https://testserver") as c:
        yield c


def login(c, name):
    assert c.post("/api/login", json={"name": name, "password": PW}, headers={"cf-connecting-ip": "192.0.2.77"}).status_code == 200


def test_roles_are_validated_and_default_to_reviewer(db):
    with pytest.raises(ValueError):
        auth.set_password(db, "x-t", PW, "admin")
    auth.set_password(db, "y-t", PW)
    db.flush()
    assert db.get(WebUser, "y-t").role == "reviewer"


def test_layout_user_reviews_and_role_shows_in_feed(client):
    login(client, "anoop-t")
    assert client.get("/api/me").json() == {"user": "anoop-t", "role": "layout"}
    assert client.post("/api/review/finding:KO-16", json={"action": "comment", "comment": "rerouted"}).status_code == 200
    feed = client.get("/api/feed").json()
    ko16 = next(i for i in feed if i["id"] == "KO-16")
    assert ko16["reviews"][-1]["user"] == "anoop-t" and ko16["reviews"][-1]["role"] == "layout"
    from app.core.db import session
    with session() as s:
        s.execute(delete(ReviewAction).where(ReviewAction.user == "anoop-t"))


def test_layout_filter_marks_board_side_items(client):
    login(client, "harsha-t")
    feed = {i["id"]: i for i in client.get("/api/feed").json()}
    assert all(feed[k]["layout"] for k in ("KO-01", "KO-12", "KO-16"))
    assert not feed["KO-03"]["layout"]
    assert all("layout" in b for b in client.get("/api/blocks").json())


def test_admin_is_not_reachable_from_web_or_mcp(client):
    """Token/user admin and design refresh are CLI-only (the owner's host); no role can reach them remotely."""
    from app.api import app
    from app.mcp_server import mcp
    import asyncio
    paths = " ".join(r.path for r in app.routes)
    assert not any(w in paths for w in ("token", "refresh", "/users", "/admin"))
    names = [t.name for t in asyncio.run(mcp.list_tools())]
    assert not any(w in n for n in names for w in ("token", "user", "refresh"))


def test_refresh_marks_new_and_fixed(db, monkeypatch):
    from app import kicad_runs, refresh, verify
    from app.ingest import run as ingest_run
    from app.core.db import session
    with session() as s:
        s.add(Finding(id="R-test-gone", source="rule", title="old", severity="medium", verdict="FAIL", rule_id="track_current"))

    def fake_verify(user):  # the design change fixed one finding and raised another
        with session() as s:
            s.get(Finding, "R-test-gone").status = "FIXED"
            s.add(Finding(id="R-test-new", source="rule", title="new", severity="medium", verdict="FAIL"))
        return "verify-test"
    monkeypatch.setattr(ingest_run, "ingest", lambda with_docs=False: None)
    monkeypatch.setattr(kicad_runs, "run", lambda k, user: f"{k}-test")
    monkeypatch.setattr(verify, "run", fake_verify)
    rid, sm = refresh.refresh(do_pull=False)
    with session() as s:
        assert s.get(Finding, "R-test-new").change == f"new in version {sm['to']}"
        assert s.get(Finding, "R-test-gone").change == f"fixed in version {sm['to']}"
        assert sm["new"] == ["R-test-new"] and sm["fixed"] == ["R-test-gone"]
        assert s.get(ToolRun, rid).summary["runs"] == {"erc": "erc-test", "drc": "drc-test", "verify": "verify-test"}
        s.execute(delete(Finding).where(Finding.id.in_(["R-test-new", "R-test-gone"])))
        s.execute(delete(ToolRun).where(ToolRun.id == rid))


def test_refresh_pull_needs_a_checkout(tmp_path):
    from app import refresh
    with pytest.raises(RuntimeError, match="design-refresh.sh"):
        refresh.pull(str(tmp_path))


def test_cli_rejects_unknown_refresh_flags():
    from app import cli
    with pytest.raises(SystemExit):
        cli.main(["design", "refresh", "--force"])
