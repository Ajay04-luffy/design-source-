"""The result envelope every tool returns. Evidence rules are enforced here, server-side:
- a PASS needs at least one TOOL-VERIFIED item with a run_id or one DATASHEET-CITED item with a location;
- excerpts from licensed documents are capped; whole files are never returned;
- explain_to_user is generated from the evidence, never written by the caller."""
import json
import os
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field, model_validator

Verdict = Literal["PASS", "FAIL", "NEEDS-REVIEW", "BLOCKED", "INFO"]
EXCERPT_MAX = 300
RESULT_MAX_BYTES = 8000


class Evidence(BaseModel):
    label: Literal["TOOL-VERIFIED", "DATASHEET-CITED"]
    tool: str | None = None          # TOOL-VERIFIED: ingest | erc | drc
    run_id: str | None = None
    file: str | None = None          # DATASHEET-CITED: document path inside the design package
    page: int | None = None
    section: str | None = None       # for JSON/Markdown sources without pages
    match: Literal["exact", "series"] | None = None
    excerpt: str | None = Field(default=None, max_length=EXCERPT_MAX)

    @model_validator(mode="after")
    def located(self):
        if self.label == "TOOL-VERIFIED" and not self.run_id:
            raise ValueError("TOOL-VERIFIED evidence needs a run_id")
        if self.label == "DATASHEET-CITED" and not (self.file and (self.page or self.section)):
            raise ValueError("DATASHEET-CITED evidence needs a file and a page or section")
        return self


class Envelope(BaseModel):
    verdict: Verdict
    summary: str
    data: dict[str, Any] | None = None
    evidence: list[Evidence] = []
    explain_to_user: str
    view_url: str | None = None

    @model_validator(mode="after")
    def no_unsupported_pass(self):
        if self.verdict == "PASS" and not self.evidence:
            raise ValueError("a PASS needs tool or citation evidence")
        return self


def cap(text, n=EXCERPT_MAX):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def view_url(refs=(), nets=(), check=None, finding=None):
    q = {k: v for k, v in (("refs", ",".join(refs)), ("nets", ",".join(nets)), ("check", check or ""),
                           ("finding", finding or "")) if v}
    return f"{os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:8080').rstrip('/')}/view?{urlencode(q)}"


def explain(evidence, doc_notes=(), extra=()):
    """What the user's Claude may and may not claim, derived from the evidence."""
    lines = []
    if not evidence:
        lines.append("No tool run or citation backs this result: anything you add is AI reasoning; label it so and never call it a pass.")
    if any(e.label == "TOOL-VERIFIED" for e in evidence):
        lines.append("Facts marked TOOL-VERIFIED come from deterministic tools (netlist parse, ERC, DRC); quote them with their run_id.")
    if any(e.match == "series" for e in evidence):
        lines.append("Some citations are series-level datasheets: don't state exact-part ratings from them; say 'series datasheet'.")
    lines.extend(doc_notes)
    lines.extend(extra)
    lines.append("Label every claim by its evidence (TOOL-VERIFIED / DATASHEET-CITED / AI reasoning) and give the user the view_url.")
    return " ".join(dict.fromkeys(lines))


def doc_note(status, mpn, refs):
    who = f"{mpn} ({', '.join(refs[:4])})" if mpn else ", ".join(refs[:4])
    if status == "missing":
        return f"No datasheet is loaded for {who}: say so and don't quote values for it."
    if status == "no_searchable_text":
        return (f"The datasheet for {who} is loaded but image-only (no searchable text): nothing could be cited from it; "
                "ask the owner or read it directly.")
    return None


def fit(env: Envelope, max_bytes=RESULT_MAX_BYTES):
    """Keep results chat-sized: trim the longest list in data until it fits, and say so."""
    def size():
        return len(env.model_dump_json())
    trimmed = False
    while size() > max_bytes and isinstance(env.data, dict):
        lists = [(k, v) for k, v in env.data.items() if k != "truncated" and isinstance(v, list) and len(v) > 1]
        if not lists:
            break
        k, v = max(lists, key=lambda kv: len(json.dumps(kv[1], default=str)))
        env.data[k] = v[: max(1, len(v) // 2)]
        tr = env.data.setdefault("truncated", [])
        if k not in tr:
            tr.append(k)
        trimmed = True
    if trimmed:
        env.summary += " (long lists trimmed to fit; use paging or a narrower query for the rest)"
    return env
