"""Design targets (app/rules/data/targets.yaml): limits that no datasheet states (e.g. phase margin ≥ 45°), each with
a reason. A target is a requirement only after the reviewer approves it in the web app (append-only, attributed);
until then results against it are NEEDS-REVIEW."""
import os

import yaml
from sqlalchemy import select

from app.core.db import session

PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "rules", "data", "targets.yaml")


def load():
    if not os.path.exists(PATH):
        return {}
    with open(PATH, encoding="utf-8") as f:
        return {t["id"]: t for t in yaml.safe_load(f) or []}


def decision(s, tid):
    """The latest approve/reject record for a target (ReviewAction target 'design_target:<id>'), or None."""
    from app.core.models import ReviewAction
    return s.scalar(select(ReviewAction).where(ReviewAction.target == f"design_target:{tid}",
                                               ReviewAction.action.in_(["accept", "reject"]))
                    .order_by(ReviewAction.at.desc()).limit(1))


def status(tid):
    """(approved, text) for a result's detail."""
    t = load().get(tid)
    if t is None:
        return False, f"design target {tid!r} is not defined in targets.yaml"
    with session() as s:
        d = decision(s, tid)
        if d and d.action == "accept":
            return True, f"design target {tid} approved by {d.user} on {d.at:%Y-%m-%d}"
        if d:
            return False, f"design target {tid} rejected by {d.user} on {d.at:%Y-%m-%d}"
    return False, f"design target {tid} pending reviewer approval"
