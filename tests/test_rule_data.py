"""Every value in app/rules/data/*.yaml carries file + page|section + excerpt, and the excerpt must really be there.
A missing excerpt fails. Datasheet match types must agree with INDEX.csv."""
import csv
import functools
import glob
import json
import os
import re
import subprocess

import pytest
import yaml
from pypdf import PdfReader

from app.core.db import DESIGN_SOURCE
from app.rules.data import HERE

CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # some PDFs use control characters as space glyphs; ingest strips them too
norm = lambda s: " ".join(CONTROL.sub("", s or "").split())


def cites(node, where=""):
    if isinstance(node, dict):
        for key in [k for k in node if k == "cite" or k.endswith("_cite")]:
            for c in node[key] if isinstance(node[key], list) else [node[key]]:
                yield f"{where}.{key}", c
        for k, v in node.items():
            if not (k == "cite" or k.endswith("_cite")):
                yield from cites(v, f"{where}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from cites(v, f"{where}[{i}]")


DEFS = os.path.join(os.path.dirname(HERE), "defs")
SIM = os.path.join(os.path.dirname(os.path.dirname(HERE)), "sim")  # model parameters and validation figures
ALL = [(os.path.basename(f), w, c) for f in sorted(glob.glob(os.path.join(HERE, "*.yaml")) + glob.glob(os.path.join(DEFS, "*.yaml"))
                                                   + glob.glob(os.path.join(SIM, "*.yaml")))
       for w, c in cites(yaml.safe_load(open(f, encoding="utf-8")))]


@functools.lru_cache(maxsize=None)
def page_texts(path, page):
    a = PdfReader(path).pages[page - 1].extract_text() or ""
    b = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-layout", path, "-"], capture_output=True, text=True).stdout
    return norm(a), norm(b)


@functools.lru_cache(maxsize=None)
def index_match():
    out = {}
    for r in csv.DictReader(open(os.path.join(DESIGN_SOURCE, "docs/datasheets/INDEX.csv"), encoding="utf-8")):
        out[f"docs/datasheets/{r['file']}"] = "exact" if "exact" in r["check"] else "series" if "series" in r["check"] else None
    return out


def test_there_are_citations():
    assert len(ALL) >= 25


@pytest.mark.parametrize("yfile,where,c", ALL, ids=[f"{y}{w}" for y, w, _ in ALL])
def test_excerpt_is_on_the_cited_page(yfile, where, c):
    assert {"file", "excerpt"} <= set(c) and ("page" in c or "section" in c), c
    path = os.path.join(DESIGN_SOURCE, c["file"])
    assert os.path.isfile(path), c["file"]
    ex = norm(c["excerpt"])
    if c["file"].endswith(".pdf"):
        assert any(ex in t for t in page_texts(path, c["page"])), f"excerpt not on {c['file']} p.{c['page']}: {ex!r}"
        for cond in c.get("conditions", []):  # a recorded test condition must be the datasheet's own words
            assert cond["kind"] in ("supply", "divider", "divider_current", "fixed", "range"), cond
            assert any(norm(cond["text"]) in t for t in page_texts(path, c["page"])), f"condition not on p.{c['page']}: {cond['text']!r}"
        if c["file"].startswith("docs/datasheets/"):
            assert c.get("match") == index_match()[c["file"]], f"match type disagrees with INDEX.csv for {c['file']}"
    else:
        text = open(path, encoding="utf-8").read()
        if path.endswith(".xml"):
            import re
            name = c["section"].split(" ", 1)[1]
            m = re.search(rf'<Pin Name="{re.escape(name)}"[^>]*>.*?</Pin>', text, re.S)
            assert m, f"no <Pin Name={name!r}> in {c['file']}"
            text = m.group()
        if path.endswith(".json"):
            node = json.loads(text)
            for part in c["section"].split("."):
                node = node[part]
            text = json.dumps(node, ensure_ascii=False)
        assert ex in norm(text.replace("\\n", " ")), f"excerpt not in {c['file']} {c.get('section')}: {ex!r}"


def test_a_wrong_excerpt_would_fail():
    a, b = page_texts(os.path.join(DESIGN_SOURCE, "hw/ref/cm5-datasheet.pdf"), 20)
    assert "max 900 mA per pin" not in a and "max 900 mA per pin" not in b


def test_seed_finding_excerpts_are_on_their_pages():
    """Known findings quote datasheets too: each DATASHEET-CITED excerpt must be on the cited page."""
    seed = yaml.safe_load(open(os.path.join(os.path.dirname(__file__), "..", "app", "seed", "known_findings.yaml"), encoding="utf-8"))
    n = 0
    for f in seed:
        for e in f.get("evidence", []):
            if e["label"] == "DATASHEET-CITED" and e["file"].endswith(".pdf"):
                n += 1
                assert any(norm(e["excerpt"]) in t for t in page_texts(os.path.join(DESIGN_SOURCE, e["file"]), e["page"])), (f["id"], e["excerpt"])
    assert n >= 3
