"""The result envelope every tool returns. Evidence rules are enforced here, server-side:
- a PASS needs at least one TOOL-VERIFIED item with a run_id or one DATASHEET-CITED item with a location;
- DATASHEET-CITED is only for vendor documents (docs/datasheets/, hw/ref/); the design package's own documents
  (schematic reference, notes, scripts) are DESIGN-NOTE: context only, never enough for a PASS;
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
    label: Literal["TOOL-VERIFIED", "DATASHEET-CITED", "DESIGN-NOTE"]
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
        if self.label != "TOOL-VERIFIED" and not (self.file and (self.page or self.section)):
            raise ValueError(f"{self.label} evidence needs a file and a page or section")
        if self.label == "DATASHEET-CITED" and not is_vendor(self.file):
            self.label, self.match = "DESIGN-NOTE", None  # one place decides, so no caller can mislabel a design note
        return self


VENDOR_DOCS = ("docs/datasheets/", "hw/ref/", "docs/UM10204.pdf")  # vendor documents; UM10204 = NXP I2C specification
PROOF = ("TOOL-VERIFIED", "DATASHEET-CITED")  # labels that can support a PASS


def is_vendor(file):
    return (file or "").startswith(VENDOR_DOCS)


class Envelope(BaseModel):
    verdict: Verdict
    summary: str
    data: dict[str, Any] | None = None
    evidence: list[Evidence] = []
    explain_to_user: str
    view_url: str | None = None

    @model_validator(mode="after")
    def no_unsupported_pass(self):
        if self.verdict == "PASS" and not any(e.label in PROOF for e in self.evidence):
            raise ValueError("a PASS needs tool or datasheet evidence (design notes don't count)")
        return self


def cap(text, n=EXCERPT_MAX):
    """At most n characters, cut at a word boundary when one is reasonably close (never mid-word if avoidable)."""
    text = " ".join((text or "").split())
    if len(text) <= n:
        return text
    cut = text[: n - 1]
    sp = cut.rfind(" ")
    if sp >= n * 0.6:
        cut = cut[:sp].rstrip(" ,;:-(")
    return cut + "…"


def short_title(text, n=100):
    return cap(text, n)


def ev_line(e):
    """One-line evidence source, e.g. 'TOOL-VERIFIED drc drc-20261122-0102' or 'DATASHEET-CITED file p. 20 (exact)'."""
    if e.label == "TOOL-VERIFIED":
        return f"TOOL-VERIFIED {e.tool} {e.run_id}"
    where = f"p. {e.page}" if e.page else e.section or ""
    return f"{e.label} {e.file} {where}" + (f" ({e.match} match)" if e.match else "")


def view_url(refs=(), nets=(), check=None, finding=None):
    q = {k: v for k, v in (("refs", ",".join(refs)), ("nets", ",".join(nets)), ("check", check or ""),
                           ("finding", finding or "")) if v}
    base = os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
    return f"{base}/view?{urlencode(q)}" if q else f"{base}/"  # nothing to highlight: the main review screen


def explain(evidence, doc_notes=(), extra=()):
    """What the user's Claude may and may not claim, derived from the evidence."""
    lines = []
    if not evidence:
        lines.append("No tool run or citation backs this result: anything you add is AI reasoning; label it so and never call it a pass.")
    if any(e.label == "TOOL-VERIFIED" for e in evidence):
        lines.append("Facts marked TOOL-VERIFIED come from deterministic tools (netlist parse, ERC, DRC); quote them with their run_id.")
    if any(e.label == "DESIGN-NOTE" for e in evidence):
        lines.append("DESIGN-NOTE items are the designer's own documents (schematic reference, notes, scripts): context only. "
                     "Say 'the design notes say'; never present them as verified or as a datasheet value.")
    if any(e.match == "series" for e in evidence):
        lines.append("Some citations are series-level datasheets: don't state exact-part ratings from them; say 'series datasheet'.")
    lines.extend(doc_notes)
    lines.extend(extra)
    lines.append("Put an evidence label next to each claim: TOOL-VERIFIED (run_id), DATASHEET-CITED (file, page, match), "
                 "DESIGN-NOTE (context only) or AI reasoning. Start any recommendation or prioritisation of your own with 'AI reasoning:'. "
                 "Give the user the view_url.")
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
