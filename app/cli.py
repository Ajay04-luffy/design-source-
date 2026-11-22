"""Admin CLI (run inside the api container):
  python -m app.cli token create <user>    prints a new MCP token once (store it in the user's connector)
  python -m app.cli token revoke <user>    revokes all of the user's tokens
  python -m app.cli token list
  python -m app.cli user create <name>     sets a web-UI password (prompted, or PCBR_PASSWORD for scripts)
  python -m app.cli user delete <name>
  python -m app.cli audit [n]              last n MCP calls
  python -m app.cli verify                 run every rule now (results, check roll-up, findings)"""
import getpass
import os
import sys

from sqlalchemy import select

from app import auth
from app.core.db import init_db, session
from app.core.models import AuditLog, McpToken, WebUser


def main(argv):
    init_db()
    cmd = argv[:2]
    with session() as s:
        if cmd == ["token", "create"] and len(argv) == 3:
            print(auth.create_token(s, argv[2]))
            print(f"(shown once; the connector header is: Authorization: Bearer <token>)", file=sys.stderr)
        elif cmd == ["token", "revoke"] and len(argv) == 3:
            print(f"revoked {auth.revoke_tokens(s, argv[2])} token(s) for {argv[2]}")
        elif cmd == ["token", "list"]:
            for t in s.scalars(select(McpToken).order_by(McpToken.created_at)):
                print(f"{t.id:4} {t.user:20} created {t.created_at:%Y-%m-%d %H:%M} "
                      f"{'revoked ' + format(t.revoked_at, '%Y-%m-%d %H:%M') if t.revoked_at else 'active'}")
        elif cmd == ["user", "create"] and len(argv) == 3:
            pw = os.environ.get("PCBR_PASSWORD") or getpass.getpass("password (12+ chars): ")
            if "PCBR_PASSWORD" not in os.environ and pw != getpass.getpass("again: "):
                sys.exit("passwords differ")
            auth.set_password(s, argv[2], pw)
            print(f"web user {argv[2]} saved")
        elif cmd == ["user", "delete"] and len(argv) == 3:
            u = s.get(WebUser, argv[2])
            if u:
                s.delete(u)
            print(f"web user {argv[2]} {'deleted' if u else 'not found'}")
        elif argv == ["verify"]:
            from app import verify
            rid = verify.run(user="local")
            from app.core.models import ToolRun
            s.expire_all()
            sm = s.get(ToolRun, rid).summary
            print(f"{rid}: {sm['results']} results {sm['by_status']}; {sm['findings']} failing subjects, {sm['fixed']} fixed")
            print("checks:", sm["checks"])
        elif argv[:1] == ["audit"]:
            n = int(argv[1]) if len(argv) > 1 else 20
            for a in reversed(s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(n)).all()):
                print(f"{a.at:%m-%d %H:%M:%S} {a.user:12} {a.tool:16} {a.verdict or '':13} {a.args}")
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
