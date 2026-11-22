"""datasheet_pins: compare each part's netlist pins with the pinout table of its own datasheet.
PASS only when, on a pinout page that names the footprint's package (family and pin count), every (number, name)
pair from the netlist starts a line of that page (a pin-function table row: number and name as its first two
tokens). Page
co-occurrence never passes. Series sheets, missing or image-only PDFs, unnamed pins, unmatched packages and tables
spread over more than two pages are NEEDS-REVIEW, citing the best pinout page found."""
import csv
import functools
import os
import re
import subprocess

from app.core.evidence import Evidence, cap
from app.rules.engine import Result, method

PIN_WORDS = re.compile(r"pin\s*(functions?|configuration|description|assignments?|connections?|definitions?|out)|pinout|"
                       r"引脚|terminal functions|\bpin\s*1\b", re.I)
# netlist names of discrete parts vs the words datasheets use (adjacency is still required)
SYNONYMS = {"G": {"G", "GATE"}, "D": {"D", "DRAIN"}, "S": {"S", "SOURCE"}, "A": {"A", "ANODE"}, "K": {"K", "CATHODE"}}
TOKEN_SPLIT = re.compile(r"[\s,]+")
MAX_PINS = 64  # larger parts (MCU, module sockets) have tables over many pages: not parsed in Phase 2


def norm_name(s):
    s = (s or "").replace("–", "-").replace("−", "-").replace("—", "-")
    return re.sub(r"[^A-Z0-9+\-]", "", s.upper().lstrip("/~"))


def package_of(footprint):
    """('SOT23', 6) from 'Package_TO_SOT_SMD:SOT-23-6', ('TSSOP', 14) from 'TSSOP-14_4.4x5mm', ('TO263', 2) ..."""
    name = footprint.split(":")[-1]
    m = re.match(r"([A-Za-z]+)-?(\d+)?(?:-(\d+))?", name)
    if not m:
        return None
    fam, a, b = m.groups()
    if fam.upper() in ("SOT", "TO") and a and b:  # SOT-23-6, TO-263-2: family includes the first number
        return (fam.upper() + a, int(b))
    if a:
        return (fam.upper(), int(a))
    return None


def package_on_page(text, pkg):
    """True if the page names this package family with the same pin count (e.g. '6-Pin SOT-23', 'SOT-23 (6)',
    'SOT-23-6', 'TSSOP-14', 'PG-TO 263-3' is TO263 with 3 pins)."""
    fam, pins = pkg
    letters, digits = re.match(r"([A-Z]+)(\d*)", fam).groups()
    fam_re = letters + (r"[\s-]?" + digits if digits else "")
    for m in re.finditer(fam_re, text, re.I):
        window = text[max(0, m.start() - 25): m.end() + 25]
        tail = text[m.end(): m.end() + 12]
        counts = {int(x) for x in re.findall(r"(\d+)[\s-]?pin", window, re.I)}
        counts |= {int(x) for x in re.findall(r"^\s*\((\d+)\)", tail)}
        counts |= {int(x) for x in re.findall(r"^[\s-](\d+)(?!\d)", tail)}
        if pins in counts:
            return True
    return False


@functools.lru_cache(maxsize=4096)
def page_text(path, page):
    return subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-layout", path, "-"],
                          capture_output=True, text=True).stdout


@functools.lru_cache(maxsize=256)
def page_count(path):
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    m = re.search(r"Pages:\s+(\d+)", out)
    return int(m.group(1)) if m else 0


def find_pair(lines, num, name):
    """The table row for this pin: a line whose first two tokens are the number and the name (either order),
    e.g. '1 VCAP O Charge pump…' or 'UVEN 1 I A low input…'. Pins elsewhere on a line don't count."""
    names = SYNONYMS.get(name, {name})
    for line in lines:
        toks = [t for t in TOKEN_SPLIT.split(line.strip()) if t]
        if len(toks) < 2:
            continue
        # pinout drawings put two pins on a line ('VCAP 1 6 ANODE'), and a page may show several parts' drawings:
        # only pin-function table rows count, never drawing lines
        if len(toks) >= 4 and toks[1].strip(".:,").isdigit() and toks[2].strip(".:,").isdigit():
            continue
        a, b = toks[0].strip(".:,"), toks[1].strip(".:,")
        if (a == num and norm_name(b) in names) or (b == num and norm_name(a) in names):
            return line.strip()
    return None


@functools.lru_cache(maxsize=1)
def _index(root):
    return {r["file"]: r for r in csv.DictReader(open(os.path.join(root, "docs/datasheets/INDEX.csv"), encoding="utf-8"))}


def datasheet_for(root, ref):
    for f, r in _index(root).items():
        if ref in [x.strip() for x in r["reference"].split(",")]:
            match = "exact" if "exact" in r["check"] else "series" if "series" in r["check"] else None
            return (f"docs/datasheets/{f}" if f else None), match, r
    return None, None, None


def check_part(root, model, ref):
    """-> (status, message, evidence list, detail)."""
    part = model.parts[ref]
    pins = [p for p in model.pins_of(ref)]
    pairs = [(p["pin"], norm_name(p["name"])) for p in pins]
    rel, match, row = datasheet_for(root, ref)
    if not rel:
        return "NEEDS-REVIEW", f"no datasheet loaded for {ref} ({part['value']})", [], {}
    path = os.path.join(root, rel)
    if len(pins) > MAX_PINS:
        return "NEEDS-REVIEW", f"{ref} has {len(pins)} pins: multi-page pin tables are not parsed in Phase 2", [], {}
    pkg = package_of(part["footprint"])
    n = page_count(path)
    texts = {p: page_text(path, p) for p in range(1, n + 1)}
    if sum(len(t.strip()) for t in texts.values()) < 20 * max(n, 1):
        return "NEEDS-REVIEW", f"{rel} has no searchable text (image-only)", [], {}
    best = None
    for p in range(1, n + 1):
        if not PIN_WORDS.search(texts[p]):
            continue
        lines = (texts[p] + "\n" + texts.get(p + 1, "")).splitlines()  # tables may run onto the next page
        found = {pr: find_pair(lines, *pr) for pr in pairs if pr[1]}
        score = sum(1 for v in found.values() if v)
        pkg_ok = bool(pkg) and package_on_page(texts[p], pkg)
        key = (pkg_ok, score)
        if best is None or key > best[0]:
            best = (key, p, found, pkg_ok)
    if best is None:
        return "NEEDS-REVIEW", f"no pinout page found in {rel}", [], {}
    (_, score), page, found, pkg_ok = best
    unnamed = [num for num, nm in pairs if not nm]
    missing = [f"{num} {nm}" for (num, nm), v in found.items() if not v]
    sample = next((v for v in found.values() if v), None)
    ev = [Evidence(label="DATASHEET-CITED", file=rel, page=page, match=match,
                   excerpt=cap(sample or f"pinout page for {part['value']}"))]
    detail = {"page": page, "package": pkg, "package_on_page": pkg_ok, "pairs": len(pairs), "found": score,
              "missing": missing, "unnamed": unnamed}
    pkg_txt = f"{pkg[0]}-{pkg[1]}" if pkg else part["footprint"]
    problems = []
    if not pkg_ok:
        named = sorted(set(re.findall(r"(?:PG-)?(?:TO|SOT|SOIC|TSSOP|MSOP|TQFP|LQFP|QFN|USON|TDSON|DFN|SOD)[\s-]?\d+(?:[\s-]\d+)?(?:\s*\(\d+\))?",
                                      texts[page], re.I)))[:4]
        problems.append(f"the pinout page does not name the footprint's package {pkg_txt}"
                        + (f" (it names: {', '.join(n.strip() for n in named)})" if named else ""))
    if missing:
        problems.append(f"{len(missing)} pin(s) not found as a (number, name) row: {', '.join(missing[:6])}")
    if unnamed:
        problems.append(f"{len(unnamed)} unnamed pin(s) can't be compared: {', '.join(unnamed[:6])}")
    if match != "exact":
        problems.append("the datasheet is a series-level match")
    if problems:
        return "NEEDS-REVIEW", f"{ref} ({part['value']}, {pkg_txt}) vs {rel} p.{page}: " + "; ".join(problems), ev, detail
    return "PASS", (f"{ref} ({part['value']}, {pkg_txt}): all {len(pairs)} pins match the pinout rows on "
                    f"{rel} p.{page} (package named on the page)"), ev, detail


@method("datasheet_pins")
def datasheet_pins(ctx, rule):
    out, m = [], ctx.model
    for group in rule.params["parts"]:
        refs = group.get("refs") or sorted((r for r, p in m.parts.items() if p["value"] == group["value"]),
                                           key=lambda r: (re.sub(r"\d", "", r), int(re.sub(r"\D", "", r) or 0)))
        refs = [r for r in refs if r in m.parts]
        if not refs:
            continue
        status, msg, ev, detail = check_part(ctx.root, m, refs[0])
        # identical copies (same value and footprint) share the verdict; a copy wired differently is checked on its own
        same = [r for r in refs[1:] if (m.parts[r]["value"], m.parts[r]["footprint"]) == (m.parts[refs[0]]["value"], m.parts[refs[0]]["footprint"])
                and sorted((p["pin"], norm_name(p["name"])) for p in m.pins_of(r)) == sorted((p["pin"], norm_name(p["name"])) for p in m.pins_of(refs[0]))]
        others = [r for r in refs[1:] if r not in same]
        ev = [ctx.tool(f"netlist: {refs[0]} pins " + ", ".join(f"{p['pin']}={p['name'] or '?'}" for p in m.pins_of(refs[0]))[:280])] + ev
        detail["related_checks"] = group.get("related", [])
        out.append(Result(rule.id, status, msg + (f" (same symbol and footprint: {', '.join(same)})" if same else ""),
                          check_ids=group.get("checks", []), refs=[refs[0]] + same, evidence=ev, detail=detail))
        for r in others:
            s2, msg2, ev2, d2 = check_part(ctx.root, m, r)
            d2["related_checks"] = group.get("related", [])
            out.append(Result(rule.id, s2, msg2, check_ids=group.get("checks", []), refs=[r],
                              evidence=[ctx.tool(f"netlist: {r} pins")] + ev2, detail=d2))
    return out
