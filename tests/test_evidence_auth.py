import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from pydantic import ValidationError

from app import auth
from app.core.evidence import Envelope, Evidence, explain, fit


def test_pass_needs_evidence():
    with pytest.raises(ValidationError):
        Envelope(verdict="PASS", summary="x", explain_to_user="x")
    Envelope(verdict="PASS", summary="x", explain_to_user="x",
             evidence=[Evidence(label="TOOL-VERIFIED", tool="erc", run_id="erc-1")])


def test_evidence_must_be_located():
    with pytest.raises(ValidationError):
        Evidence(label="TOOL-VERIFIED", tool="erc")
    with pytest.raises(ValidationError):
        Evidence(label="DATASHEET-CITED", file="a.pdf")
    with pytest.raises(ValidationError):
        Evidence(label="DATASHEET-CITED", file="a.pdf", page=1, excerpt="x" * 301)


def test_explain_rules():
    assert "AI reasoning" in explain([])
    series = [Evidence(label="DATASHEET-CITED", file="docs/datasheets/a.pdf", page=1, match="series")]
    assert "series-level" in explain(series)
    note = [Evidence(label="DATASHEET-CITED", file="docs/Board-Stackup.md", section="Board-Stackup.md")]
    assert note[0].label == "DESIGN-NOTE" and "context only" in explain(note)
    with pytest.raises(ValueError):  # a PASS can't rest on design notes alone
        Envelope(verdict="PASS", summary="s", explain_to_user="e", evidence=note)


def test_fit_trims_long_lists():
    env = fit(Envelope(verdict="INFO", summary="s", explain_to_user="e", data={"pins": [{"n": i} for i in range(5000)]}))
    assert len(env.model_dump_json()) <= 8100 and env.data["truncated"] == ["pins"] and "trimmed" in env.summary


def test_tokens(db):
    t = auth.create_token(db, "prof")
    assert t.startswith("pcbr_") and auth.user_for_token(db, t) == "prof"
    assert auth.user_for_token(db, t + "x") is None and auth.user_for_token(db, None) is None
    assert auth.revoke_tokens(db, "prof") == 1 and auth.user_for_token(db, t) is None
    db.rollback()


def test_passwords(db):
    auth.set_password(db, "aj", "correct horse battery")
    assert auth.check_password(db, "aj", "correct horse battery") and not auth.check_password(db, "aj", "nope")
    assert not auth.check_password(db, "nobody", "x")
    with pytest.raises(ValueError):
        auth.set_password(db, "aj", "short")
    db.rollback()


def test_rate_limit_window_with_frozen_clock(db):
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(10):
        assert not auth.is_blocked(db, "203.0.113.9", "web", now=t0)
        auth.record_failure(db, "203.0.113.9", "web", "bad password", now=t0 + timedelta(seconds=i))
    assert auth.is_blocked(db, "203.0.113.9", "web", now=t0 + timedelta(minutes=1))
    assert not auth.is_blocked(db, "203.0.113.10", "web", now=t0 + timedelta(minutes=1))  # other IP
    assert not auth.is_blocked(db, "203.0.113.9", "mcp", now=t0 + timedelta(minutes=1))   # other surface
    assert auth.retry_after_minutes(db, "203.0.113.9", "web", now=t0 + timedelta(minutes=1)) == 15
    assert not auth.is_blocked(db, "203.0.113.9", "web", now=t0 + timedelta(minutes=15, seconds=10))  # expired
    db.rollback()


def test_client_ip_prefers_cloudflare():
    assert auth.client_ip({"cf-connecting-ip": "198.51.100.7", "x-forwarded-for": "10.0.0.1"}, "172.18.0.5") == "198.51.100.7"
    assert auth.client_ip({"x-forwarded-for": "192.0.2.4, 10.0.0.1"}, "172.18.0.5") == "192.0.2.4"
    assert auth.client_ip({}, "172.18.0.5") == "172.18.0.5"
    assert auth.client_ip({"cf-connecting-ip": "not-an-ip"}, None) == "?"


def test_bearer_middleware_blocks_bad_tokens_but_not_valid_ones(ingested):
    from app.core.db import session
    from app.mcp_server import BearerAuth, current_user

    async def ok(scope, receive, send):
        body = current_user.get().encode()
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": body})

    with session() as s:
        good = auth.create_token(s, "prof")
    ip = {"cf-connecting-ip": "198.51.100.77"}

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=BearerAuth(ok)), base_url="http://mcp") as c:
            codes = [(await c.post("/mcp", headers={**ip, "authorization": "Bearer pcbr_wrong"})).status_code for _ in range(11)]
            no_token = (await c.post("/mcp", headers=ip)).status_code
            valid = await c.post("/mcp", headers={**ip, "authorization": f"Bearer {good}"})
            other_ip = (await c.post("/mcp", headers={"cf-connecting-ip": "198.51.100.78"})).status_code
            return codes, no_token, valid, other_ip
    codes, no_token, valid, other_ip = asyncio.run(go())
    assert codes[:10] == [401] * 10 and codes[10] == 429
    assert no_token == 429
    assert valid.status_code == 200 and valid.text == "prof"
    assert other_ip == 401
