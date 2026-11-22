"""Declarative rule engine. Rules live in app/rules/defs/*.yaml; each names a registered method.
Guards applied to every result here (not in the rules):
- no PASS without TOOL-VERIFIED (run_id) or DATASHEET-CITED evidence (DESIGN-NOTE is context only);
- no PASS whose verdict rests on a design-note value (detail["design_note_basis"]) or on a requirement that no document
  in the repo states (detail["uncited_requirement"]);
- no PASS while a cited value's datasheet test condition is not met or not verified (detail["conditions"]);
- no PASS from a simulation model that has not reproduced its cited datasheet figure (detail["models"], validated);
- a result that depends on an estimate is NEEDS-REVIEW unless its margin is at least 30 %;
- per check, the worst result wins."""
import glob
import os
from dataclasses import dataclass, field

import yaml

from app.core.evidence import PROOF, Evidence

HERE = os.path.dirname(__file__)
STATUSES = ("PASS", "NEEDS-REVIEW", "BLOCKED", "FAIL")  # increasing severity for the roll-up
ESTIMATE_MIN_MARGIN = 0.30
METHODS = {}


def method(name):
    def reg(fn):
        METHODS[name] = fn
        return fn
    return reg


@dataclass
class Rule:
    id: str
    method: str
    description: str = ""
    check_ids: list = field(default_factory=list)
    applies_to: list = field(default_factory=list)
    params: dict = field(default_factory=dict)
    severity: str = "medium"
    pass_criteria: str = ""


@dataclass
class Result:
    rule_id: str
    status: str
    message: str
    check_ids: list = field(default_factory=list)
    refs: list = field(default_factory=list)
    nets: list = field(default_factory=list)
    locations: list = field(default_factory=list)     # [{x, y, label}]
    evidence: list = field(default_factory=list)      # [Evidence]
    estimates: list = field(default_factory=list)     # ["ESTIMATE: 0.1 pF/mm trace capacitance", ...]
    margin: float | None = None                       # (limit - worst case) / limit
    fix: str | None = None                            # our suggestion: always starts with "AI reasoning:"
    detail: dict = field(default_factory=dict)

    @property
    def fingerprint(self):
        subject = f"{','.join(sorted(self.refs))}|{','.join(sorted(self.nets))}"
        fp = f"{self.rule_id}|{subject if subject != '|' else self.message.split(':')[0]}"  # board-level: e.g. "ERC pin_not_driven"
        return fp + (f"|{self.detail['subject']}" if self.detail.get("subject") else "")  # per-pin rules: one subject per pin


@dataclass
class Context:
    model: object                   # app.ingest.model.Model
    ref: dict                       # schematic-reference.json (enrichment only)
    run_id: str                     # the verify run: TOOL-VERIFIED evidence for model-derived facts
    root: str                       # design package folder (datasheets etc.)
    session: object = None          # DB session, for ERC/DRC runs and documents (optional in mutation runs)
    erc: dict | None = None         # latest ERC/DRC summaries, if any
    drc: dict | None = None

    def tool(self, excerpt):
        return Evidence(label="TOOL-VERIFIED", tool="verify", run_id=self.run_id, excerpt=excerpt[:300])


def register_methods():
    from app.rules import calc, datasheet, digital, graph, pcb, sim_results  # noqa: F401  (importing registers their @method functions)


def load_rules(only=None):
    register_methods()
    rules = []
    for f in sorted(glob.glob(os.path.join(HERE, "defs", "*.yaml"))):
        with open(f, encoding="utf-8") as fh:
            for d in yaml.safe_load(fh) or []:
                d["pass_criteria"] = d.pop("pass", "")
                r = Rule(**d)
                if only is None or r.id in only:
                    rules.append(r)
    unknown = [r.method for r in rules if r.method not in METHODS]
    if unknown:
        raise ValueError(f"rules use unregistered methods: {unknown}")
    return rules


def guard(res):
    """The engine-level evidence rules, applied to every result. A would-be PASS that breaks any of them becomes
    NEEDS-REVIEW, and every reason is named in the message (the reviewer sees all that is open, not just the first)."""
    if res.status == "PASS":
        d, why = res.detail, []
        if not any(e.label in PROOF for e in res.evidence):
            why.append("no tool or datasheet evidence, so not a pass")
        if d.get("design_note_basis"):
            why.append(f"rests on design-note value(s), context only: {'; '.join(d['design_note_basis'])[:200]}")
        if d.get("uncited_requirement"):
            why.append(f"requirement not cited: {'; '.join(d['uncited_requirement'])[:200]}")
        open_conds = [c for c in d.get("conditions", []) if c["status"] in ("not met", "unverified")]
        if open_conds:
            why.append("datasheet condition " + "; ".join(
                f"{c['text']}: {c['status']}{' – ' + c['design'] if c.get('design') else ''}" for c in open_conds)[:240])
        if d.get("internal_compensation"):  # owner rule: loop results on internally compensated parts never decide
            why.append(f"loop analysis on an internally compensated part ({d['internal_compensation']}): never decides")
        unval = [m["id"] for m in d.get("models", []) if not m.get("validated")]
        if unval:
            why.append(f"model not validated: {', '.join(unval)}")
        if res.estimates and (res.margin is None or res.margin < ESTIMATE_MIN_MARGIN):
            m = "unknown" if res.margin is None else f"{res.margin:.0%}"
            why.append(f"depends on an estimate and the margin is {m}, below {ESTIMATE_MIN_MARGIN:.0%}")
        if why:
            res.status = "NEEDS-REVIEW"
            res.message += "".join(f" ({w})" for w in why)
    if res.status == "FAIL" and res.detail.get("uncited_requirement"):  # a limit nobody has established can't fail a design
        res.status = "NEEDS-REVIEW"
        res.message += f" (would fail; requirement not established: {'; '.join(res.detail['uncited_requirement'])[:200]})"
    if res.fix and not res.fix.startswith("AI reasoning:"):
        res.fix = "AI reasoning: " + res.fix
    return res


def run(ctx, rules=None):
    register_methods()
    rules = rules if rules is not None else load_rules()
    out = []
    for r in rules:
        for res in METHODS[r.method](ctx, r) or []:
            res.check_ids = res.check_ids or list(r.check_ids)
            out.append(guard(res))
    return out


def rollup(results, check_ids):
    """check id -> worst status among the results mapped to it (None if no rule covered it)."""
    rank = {s: i for i, s in enumerate(STATUSES)}
    worst = {}
    for res in results:
        for cid in res.check_ids:
            if cid in check_ids and (cid not in worst or rank[res.status] > rank[worst[cid]]):
                worst[cid] = res.status
    return worst


def load_checks_map():
    with open(os.path.join(HERE, "checks_map.yaml"), encoding="utf-8") as fh:
        return {c["id"]: c for c in yaml.safe_load(fh)}
