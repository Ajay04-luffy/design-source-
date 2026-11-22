"""Design refresh (owner): pull main, re-ingest, re-run ERC/DRC/verify, record the version, mark findings new/fixed.

The container has no git checkout (design-source is mounted read-only), so the pull happens on the host in
scripts/design-refresh.sh, which then runs `python -m app.cli design refresh --no-pull` here."""
import os
import subprocess
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.db import DESIGN_SOURCE, session
from app.core.models import DesignVersion, Finding, ToolRun

REPO = os.environ.get("REPO_DIR") or os.path.dirname(os.path.abspath(DESIGN_SOURCE))


def pull(repo=REPO):
    if not os.path.isdir(os.path.join(repo, ".git")):
        raise RuntimeError(f"no git checkout at {repo}: run scripts/design-refresh.sh on the host (it pulls, then refreshes)")
    git = lambda *a: subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
    if git("rev-parse", "--abbrev-ref", "HEAD") != "main":
        raise RuntimeError("design refresh pulls main: check out main first")
    git("pull", "--ff-only", "origin", "main")
    return git("rev-parse", "HEAD")


def open_findings(s):
    """Open findings of the active version (ingest findings belong to one version; the rest carry over)."""
    vid = s.scalar(select(DesignVersion.id).where(DesignVersion.active))
    return vid, {f.id for f in s.scalars(select(Finding).where(Finding.status.notin_(("FIXED", "SUPERSEDED"))))
                 if f.source != "ingest" or f.version_id == vid}


def mark(s, before, after, vid):
    """Marks only what this refresh changed; earlier marks are cleared so the feed shows the latest refresh."""
    for f in s.scalars(select(Finding).where(Finding.change.isnot(None))):
        f.change = None
    for fid in before - after:
        f = s.get(Finding, fid)
        f.status, f.change = "FIXED", f"fixed in version {vid}"
    for fid in after - before:
        s.get(Finding, fid).change = f"new in version {vid}"


def refresh(do_pull=True, with_docs=False, user="system"):
    from app import kicad_runs, verify
    from app.ingest.run import ingest
    head = pull() if do_pull else None
    with session() as s:
        old, before = open_findings(s)
    ingest(with_docs=with_docs)
    runs = {k: kicad_runs.run(k, user=user) for k in ("erc", "drc")}
    runs["verify"] = verify.run(user=user)
    with session() as s:
        new, after = open_findings(s)
        mark(s, before, after, new)
        rid = f"refresh-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
        sm = {"from": old, "to": new, "git": head or os.environ.get("DESIGN_GIT_HASH"), "runs": runs,
              "new": sorted(after - before), "fixed": sorted(before - after)}
        s.add(ToolRun(id=rid, kind="refresh", version_id=new, tool_version="app.refresh", args=[], status="done", user=user,
                      summary=sm, started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc)))
    return rid, sm
