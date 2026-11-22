"""Bearer tokens for /mcp, web passwords, and the per-IP failure rate limit shared by both."""
import hashlib
import hmac
import ipaddress
import os
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import func, select

from app.core.models import AuthFailure, McpToken, WebUser

_ph = PasswordHasher()


TEST_PREFIX = "test-"  # reserved for test tooling (scripts/mcp-inspector-test.sh, scripts/ui-e2e.sh): hidden from the feed


def is_test_user(name):
    return (name or "").startswith(TEST_PREFIX) or name == "local"  # "local" = in-process calls without HTTP auth


def _pepper():
    p = os.environ.get("MCP_TOKEN_PEPPER", "")
    if len(p) < 32:
        raise RuntimeError("MCP_TOKEN_PEPPER must be set (32+ random characters) in .env")
    return p.encode()


def token_hash(token):
    return hmac.new(_pepper(), token.encode(), hashlib.sha256).hexdigest()


def create_token(s, user):
    token = "pcbr_" + secrets.token_urlsafe(32)  # 256 bits
    s.add(McpToken(user=user, token_hash=token_hash(token)))
    s.flush()
    return token


def revoke_tokens(s, user):
    rows = s.scalars(select(McpToken).where(McpToken.user == user, McpToken.revoked_at.is_(None))).all()
    for t in rows:
        t.revoked_at = datetime.now(timezone.utc)
    return len(rows)


def user_for_token(s, token):
    if not token:
        return None
    t = s.scalar(select(McpToken).where(McpToken.token_hash == token_hash(token), McpToken.revoked_at.is_(None)))
    return t.user if t else None


ROLES = ("owner", "reviewer", "layout")  # all can review; token/user admin and design refresh are the owner's (CLI on the host)


def set_password(s, name, password, role=None):
    if len(password) < 12:
        raise ValueError("password must be at least 12 characters")
    u = s.get(WebUser, name) or WebUser(name=name, password_hash="", role="reviewer")
    u.password_hash = _ph.hash(password)
    if role:
        set_role(s, u, role)
    s.merge(u)


def set_role(s, u, role):
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    u.role = role


def roles(s):
    return {u.name: u.role for u in s.scalars(select(WebUser))}


def check_password(s, name, password):
    u = s.get(WebUser, name)
    try:
        return bool(u) and _ph.verify(u.password_hash, password)
    except VerificationError:
        return False


# ---------------------------------------------------------------- rate limit

def max_failures():
    return int(os.environ.get("AUTH_MAX_FAILURES", "10"))


def window():
    return timedelta(minutes=int(os.environ.get("AUTH_WINDOW_MIN", "15")))


def client_ip(headers, peer):
    """CF-Connecting-IP is set by Cloudflare at the edge (the tunnel is the only way in from outside).
    Without it the request is local; nginx sets X-Forwarded-For to the real peer."""
    ip = headers.get("cf-connecting-ip") or (headers.get("x-forwarded-for") or "").split(",")[0].strip() or peer or "?"
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return "?"


def is_blocked(s, ip, surface, now=None):
    now = now or datetime.now(timezone.utc)
    n = s.scalar(select(func.count()).select_from(AuthFailure).where(
        AuthFailure.ip == ip, AuthFailure.surface == surface, AuthFailure.blocked.is_(False),
        AuthFailure.at > now - window()))
    return n >= max_failures()


def record_failure(s, ip, surface, detail, blocked=False, now=None):
    s.add(AuthFailure(ip=ip, surface=surface, detail=detail[:200], blocked=blocked,
                      **({"at": now} if now else {})))
    s.flush()


def retry_after_minutes(s, ip, surface, now=None):
    now = now or datetime.now(timezone.utc)
    oldest = s.scalar(select(AuthFailure.at).where(
        AuthFailure.ip == ip, AuthFailure.surface == surface, AuthFailure.blocked.is_(False),
        AuthFailure.at > now - window()).order_by(AuthFailure.at.desc()).offset(max_failures() - 1).limit(1))
    return max(1, int(((oldest + window()) - now).total_seconds() // 60) + 1) if oldest else 1
