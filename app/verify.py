"""Verification run: build the model from the ingested KiCad sources, run every rule, store the results, roll the
mapped checks up (worst result wins) and keep one finding per failing subject (re-runs update it; gone -> FIXED)."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.db import DATA_DIR, session
from app.core.models import Check, DesignVersion, Finding, RuleResult, ToolRun
from app.kicad_runs import new_run_id
from app.rules import engine
from app.rules.engine import STATUSES, Context


def finding_id(fingerprint):
    return "R-" + hashlib.sha1(fingerprint.encode()).hexdigest()[:12]


def split_statements(text):
    """A check text without a hand-made split: one statement per sentence (human checks; all uncovered)."""
    return [s for s in re.split(r"(?<=[.;?])\s+(?=[A-Z0-9])", text.strip()) if s]


def check_status(cid, spec, results, text=""):
    """-> (status, coverage). Each statement is covered by the results of its rules on the check (optionally only
    those on its refs); its status is their worst. FAIL if a covered statement fails; PASS only when every statement
    is covered and passes; otherwise NEEDS-REVIEW (BLOCKED if that is the worst covered status)."""
    sts = spec.get("statements") or ([{"text": f"{cid} by {rid}", "rules": [rid]} for rid in spec["rules"]] if spec.get("rules") else
                                     [{"text": t} for t in split_statements(text)])  # no split: every mapped rule must answer
    mine = [r for r in results if cid in r.check_ids]
    rows = []
    for st in sts:
        hit = [r for r in mine if r.rule_id in st.get("rules", []) and (not st.get("refs") or set(st["refs"]) & set(r.refs))
               and (not st.get("subjects") or any(sub in (r.detail or {}).get("subject", "") for sub in st["subjects"]))]
        rows.append({"text": st["text"], "status": max((r.status for r in hit), key=STATUSES.index) if hit else None,
                     **({"note": st["note"]} if st.get("note") else {})})
    covered = [r["status"] for r in rows if r["status"]]
    worst = max(covered, key=STATUSES.index) if covered else "NEEDS-REVIEW"
    if worst == "PASS" and len(covered) < len(rows):
        worst = "NEEDS-REVIEW"
    return worst, {"covered": len(covered), "total": len(rows), "statements": rows,
                   "uncovered": [r["text"] for r in rows if not r["status"]]}


def run(user="system", model=None):
    from app.services import latest_run
    with session() as s:
        dv = s.scalar(select(DesignVersion).where(DesignVersion.active))
        if dv is None:
            raise RuntimeError("no design ingested")
        vid, rid = dv.id, new_run_id("verify")
        erc = latest_run(s, "erc")
        erc_sm = {**erc.summary, "run_id": erc.id} if erc and "all_checks" in (erc.summary or {}) else None
        s.add(ToolRun(id=rid, kind="verify", version_id=vid, tool_version="app.rules", args=[], status="running",
                      user=user, started_at=datetime.now(timezone.utc)))
    try:
        return _run(rid, vid, erc_sm, model)
    except Exception as e:
        with session() as s:
            r = s.get(ToolRun, rid)
            r.status, r.summary, r.finished_at = "error", {"error": str(e)[:2000]}, datetime.now(timezone.utc)
        raise


def _run(rid, vid, erc_sm, model):
    from app.ingest.model import build_model
    root = os.path.join(DATA_DIR, "design", vid)
    with open(os.path.join(root, "docs/schematic-reference/schematic-reference.json"), encoding="utf-8") as f:
        ref = json.load(f)
    rules = engine.load_rules()
    results = engine.run(Context(model=model or build_model(root), ref=ref, run_id=rid, root=root, erc=erc_sm), rules)
    sev = {r.id: r.severity for r in rules}
    cmap = engine.load_checks_map()
    with session() as s:
        for x in results:
            s.add(RuleResult(run_id=rid, rule_id=x.rule_id, check_ids=x.check_ids, status=x.status, message=x.message,
                             refs=x.refs, nets=x.nets, locations=x.locations,
                             evidence=[e.model_dump(exclude_none=True) for e in x.evidence], estimates=x.estimates,
                             margin=x.margin, fix=x.fix, detail=x.detail, fingerprint=x.fingerprint[:300]))
        checks, coverage = {}, {}
        for cid, spec in cmap.items():
            if spec["method"] != "rules":
                continue
            c = s.get(Check, cid)
            if c:
                c.status, coverage[cid] = check_status(cid, spec, results, c.text)
                checks[cid] = c.status
        fails = {}
        for x in results:
            if x.status == "FAIL":
                fails.setdefault(finding_id(x.fingerprint), x)
        prior = {f.id: f for f in s.scalars(select(Finding).where(Finding.source == "rule"))}
        for fid, x in fails.items():
            old = prior.get(fid)
            s.merge(Finding(id=fid, version_id=vid, source="rule", check_id=(x.check_ids or [None])[0], title=x.message,
                            severity=sev.get(x.rule_id, "medium"), verdict="FAIL",
                            status="OPEN" if not old or old.status == "FIXED" else old.status,
                            evidence=[e.model_dump(exclude_none=True) for e in x.evidence], refs=x.refs, nets=x.nets,
                            scope="parts" if x.refs or x.nets else "board", locations=x.locations, note=x.fix, rule_id=x.rule_id,
                            **({"created_at": old.created_at} if old else {})))
        fixed = [f for fid, f in prior.items() if fid not in fails and f.status != "FIXED"]
        for f in fixed:
            f.status = "FIXED"
        counts = {st: sum(1 for x in results if x.status == st) for st in STATUSES}
        r = s.get(ToolRun, rid)
        r.status, r.finished_at = "done", datetime.now(timezone.utc)
        r.summary = {"results": len(results), "by_status": counts, "checks": checks, "coverage": coverage, "findings": len(fails),
                     "fixed": len(fixed), "erc_run": erc_sm and erc_sm["run_id"],
                     "by_rule": {rule.id: {st: n for st in STATUSES if (n := sum(1 for x in results if x.rule_id == rule.id and x.status == st))}
                                 for rule in rules}}
    try:  # one report per verification run; a report failure must not lose the run
        from app import report
        with session() as s:
            rep = report.create(s, "verify", rid, user="system")
    except Exception as e:
        rep = None
        with session() as s:
            s.get(ToolRun, rid).summary = {**s.get(ToolRun, rid).summary, "report_error": str(e)[:500]}
    with session() as s:
        if rep:
            s.get(ToolRun, rid).summary = {**s.get(ToolRun, rid).summary, "report": rep}
    return rid
