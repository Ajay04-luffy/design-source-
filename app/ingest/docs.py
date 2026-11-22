"""Index documents for search: datasheets (INDEX.csv metadata), CM5 datasheet, manual, sheets PDF, notes, reference JSON.
Chunks keep page numbers and carry refdes/MPN metadata so a lookup on "U7" pulls U7's datasheet."""
import csv
import hashlib
import json
import os
import re
import subprocess

from pypdf import PdfReader
from sqlalchemy import delete

from app.core.db import session
from app.core.models import Chunk, Document

CHUNK, OVERLAP = 1200, 200
MIN_CHARS_PER_PAGE = 20  # below this on average the PDF is treated as image-only
REF_RE = re.compile(r"\b([A-Z]{1,3}\d{1,3})\b")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def windows(text):
    """Overlapping windows of cleaned text; windows that are mostly glyph garbage (broken font maps) are skipped."""
    text = re.sub(r"[ \t]+", " ", CONTROL.sub(" ", text)).strip()
    i = 0
    while i < len(text):
        w = text[i:i + CHUNK]
        if sum(ch.isascii() and ch.isalnum() for ch in w) >= 0.3 * len(w.replace(" ", "").replace("\n", "")):
            yield w
        i += CHUNK - OVERLAP


GLUED = re.compile(r"[A-Za-z]{20,}")  # 20+ letters without a space: words run together by the text layer


JUNK = re.compile(r"/(?:c|g|gid|uni)[0-9A-Fa-f]{1,5}\b")  # symbol-font glyph names leaked as text, e.g. "/c45 /c61"


def glued(text):
    """Garbled-text score: words run together plus symbol-font glyph-name junk."""
    return len(GLUED.findall(text)) + len(JUNK.findall(text))


def pdftotext_page(path, n):
    try:
        return subprocess.run(["pdftotext", "-f", str(n), "-l", str(n), "-layout", path, "-"],
                              capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def pdf_pages(path, stats=None):
    """pypdf per page; garbled pages (3+ glued words or symbol-font junk tokens) are re-extracted with pdftotext -layout,
    and the less garbled version is kept."""
    try:
        pages = [(p.extract_text() or "") for p in PdfReader(path).pages]
    except Exception:  # corrupt/encrypted PDF: indexed as no searchable text, never silently dropped
        return []
    for i, t in enumerate(pages):
        if glued(t) >= 3:
            alt = pdftotext_page(path, i + 1)
            if alt.strip() and glued(alt) < glued(t):
                pages[i] = alt
                if stats is not None:
                    stats["reextracted"] = stats.get("reextracted", 0) + 1
    return pages


def match_of(check):
    c = check.lower()
    return "exact" if "exact" in c else "series" if "series" in c else None


def split_refs(s):
    return [r.strip() for r in s.split(",") if r.strip()]


def plan(root):
    """(document fields, source) for every document to index."""
    D = lambda *a: os.path.join(root, *a)
    out = []
    for r in csv.DictReader(open(D("docs/datasheets/INDEX.csv"), encoding="utf-8")):
        base = dict(kind="datasheet", mpn=r["mpn"], refs=split_refs(r["reference"]), manufacturer=r["manufacturer"],
                    index_check=r["check"], match=match_of(r["check"]), licensed_private=True)
        if "MISSING" in r["check"] or not r["file"]:
            out.append((dict(base, file=None, text_status="missing"), None))
        else:
            out.append((dict(base, file=f"docs/datasheets/{r['file']}"), ("pdf", D("docs/datasheets", r["file"]))))
    out.append((dict(kind="cm5", file="hw/ref/cm5-datasheet.pdf", mpn="CM5", refs=["J57", "J58"],
                     manufacturer="Raspberry Pi", index_check="owner-supplied CM5 datasheet", match="exact",
                     licensed_private=True), ("pdf", D("hw/ref/cm5-datasheet.pdf"))))
    out.append((dict(kind="standard", file="docs/UM10204.pdf", mpn="UM10204", manufacturer="NXP", index_check="owner-supplied I2C-bus specification, Rev. 4",
                     match="exact", licensed_private=True), ("pdf", D("docs/UM10204.pdf"))))
    for rel, kind in (("docs/Schematic-Validation-Manual.pdf", "manual"), ("docs/Schematic-all-sheets.pdf", "sheets_pdf")):
        out.append((dict(kind=kind, file=rel, licensed_private=False), ("pdf", D(rel))))
    for rel in ("README.md", "docs/Board-Stackup.md"):
        out.append((dict(kind="notes", file=rel, licensed_private=False), ("text", D(rel))))
    out.append((dict(kind="reference_json", file="docs/schematic-reference/schematic-reference.json",
                     licensed_private=False), ("refjson", D("docs/schematic-reference/schematic-reference.json"))))
    return out


def refjson_chunks(path):
    """One chunk per check, circuit row and power-tree line; page = None (cite by section)."""
    ref = json.load(open(path, encoding="utf-8"))
    for c in ref["checks"]:
        yield f"Check {c['id']} ({c['type']}, chapter: {c['chapter']}): {c['text']}", [], [c["id"]]
    for circ in ref["circuits"]:
        for b in circ.get("blocks", []):
            for row in b.get("rows", []):
                text = f"{circ['title']} / {b['title']}: parts {', '.join(row['parts'])}. {row.get('connected_between', '')} {row['why']}"
                yield text, row["parts"], []
    yield "Power tree: " + " | ".join(ref["power_tree"]), [], []
    pins = ref["mcu_pins"]
    for i in range(0, len(pins), 10):  # MCU (U11 STM32H743) pin table, 10 pins per chunk
        part = pins[i:i + 10]
        yield ("MCU U11 STM32H743IIT6 pin table: " + "; ".join(f"{m['pin']} = net {m['net']} ({m['function']})" for m in part),
               ["U11"], [])
    for st in ref["operating_states"]:
        yield f"Operating state '{st['state']}': {st['behaviour']}", [], []


def ingest_docs(root, embed_batch=64, only=None):
    """only: optional set of document files or MPNs (MISSING rows have no file) to index; used by tests."""
    from app.core.rag import embedder  # lazy: model load is slow
    model = embedder()
    stats = {}
    with session() as s:
        s.execute(delete(Chunk))
        s.execute(delete(Document))
        for fields, src in plan(root):
            if only is not None and fields.get("file") not in only and fields.get("mpn") not in only:
                continue
            doc = Document(text_status=fields.pop("text_status", "ok"), **fields)
            s.add(doc)
            s.flush()
            rows = []
            if src and src[0] == "pdf":
                doc.sha256 = sha256(src[1])
                pages = pdf_pages(src[1], stats)
                doc.pages = len(pages)
                if not pages or sum(len(p.strip()) for p in pages) / len(pages) < MIN_CHARS_PER_PAGE:
                    doc.text_status = "no_searchable_text"
                else:
                    for i, t in enumerate(pages, 1):
                        for w in windows(t):
                            rows.append((i, w, doc.refs, [doc.mpn] if doc.mpn else []))
            elif src and src[0] == "text":
                doc.sha256 = sha256(src[1])
                for w in windows(open(src[1], encoding="utf-8").read()):
                    rows.append((None, w, sorted(set(REF_RE.findall(w)))[:40], []))
            elif src and src[0] == "refjson":
                doc.sha256 = sha256(src[1])
                for text, refs, _ in refjson_chunks(src[1]):
                    rows.append((None, text, refs or sorted(set(REF_RE.findall(text)))[:40], []))
            for i in range(0, len(rows), embed_batch):
                batch = rows[i:i + embed_batch]
                vecs = list(model.embed([f"{r[1]}" for r in batch]))
                s.add_all(Chunk(document_id=doc.id, page=p, text=t, refs=refs, mpns=mpns, embedding=v.tolist())
                          for (p, t, refs, mpns), v in zip(batch, vecs))
            s.flush()
    return stats
