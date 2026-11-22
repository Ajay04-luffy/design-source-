"""Mutation tests: inject known bugs into a copy of the KiCad design, run every rule, and check each bug is caught.
    python -m app.mutate            all mutations; prints the catch-rate table and stores it under DATA_DIR/reports/mutations/
Caught = the named rule has more FAIL (or NEEDS-REVIEW) results on the mutated subject than on the clean baseline."""
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone

from app.core.db import DATA_DIR, DESIGN_SOURCE

SCH = "hw/mainboard"
PCB = "hw/v2/mainboard.kicad_pcb"


def copy_design(src, dst):
    shutil.copytree(os.path.join(src, "hw"), os.path.join(dst, "hw"), ignore=shutil.ignore_patterns("*.kicad_prl"))
    for d in ("docs", "scripts"):  # read-only inputs: datasheets, schematic reference
        os.symlink(os.path.join(src, d), os.path.join(dst, d))


def edit(path, fn):
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    lines = fn(lines)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def sheet_of(root, ref):
    for f in sorted(os.listdir(os.path.join(root, SCH))):
        if f.endswith(".kicad_sch") and f'(property "Reference" "{ref}"' in open(os.path.join(root, SCH, f), encoding="utf-8").read():
            return os.path.join(root, SCH, f)
    raise LookupError(ref)


def drop_symbol(root, ref):
    """The generated schematic has one top-level item per line."""
    def fn(lines):
        hit = [i for i, l in enumerate(lines) if l.startswith("(symbol (lib_id") and f'(property "Reference" "{ref}"' in l]
        assert len(hit) == 1, (ref, hit)
        return lines[:hit[0]] + lines[hit[0] + 1:]
    edit(sheet_of(root, ref), fn)


def drop_footprint(root, ref):
    def fn(lines):
        i = next(i for i, l in enumerate(lines) if f'(property "Reference" "{ref}"' in l)
        start = next(j for j in range(i, -1, -1) if lines[j].startswith("\t(footprint "))
        end = next(j for j in range(i, len(lines)) if lines[j] == "\t)")
        return lines[:start] + lines[end + 1:]
    edit(os.path.join(root, PCB), fn)


def set_value(root, ref, old, new):
    def fn(lines):
        hit = [i for i, l in enumerate(lines) if l.startswith("(symbol (lib_id") and f'(property "Reference" "{ref}"' in l]
        assert len(hit) == 1 and f'(property "Value" "{old}"' in lines[hit[0]], (ref, old)
        lines[hit[0]] = lines[hit[0]].replace(f'(property "Value" "{old}"', f'(property "Value" "{new}"', 1)
        return lines
    edit(sheet_of(root, ref), fn)


def swap_labels(root, sheet, a, b, near):
    """Swap two global labels on one sheet: only the pair nearest to `near` (the MCU pins, not the test points)."""
    def fn(lines):
        def pick(name):
            cand = [(i, l) for i, l in enumerate(lines) if l.startswith(f'(global_label "{name}"')]
            xy = lambda l: tuple(map(float, re.search(r"\(at ([\d.]+) ([\d.]+)", l).groups()))
            return min(cand, key=lambda c: (xy(c[1])[0] - near[0]) ** 2 + (xy(c[1])[1] - near[1]) ** 2)[0]
        ia, ib = pick(a), pick(b)
        lines[ia] = lines[ia].replace(f'"{a}"', f'"{b}"', 1)
        lines[ib] = lines[ib].replace(f'"{b}"', f'"{a}"', 1)
        return lines
    edit(os.path.join(root, SCH, sheet), fn)


POINT = re.compile(r"\((at|xy) ([\d.-]+) ([\d.-]+)")


def copy_group(root, ref, new_ref, radius=12.0):
    """Duplicate a part with the power symbols and labels sitting on its pins (the generated sheets wire by placement),
    shifted to an empty spot on the same sheet, with fresh UUIDs and references."""
    path = sheet_of(root, ref)

    def fn(lines):
        i = next(i for i, l in enumerate(lines) if l.startswith("(symbol (lib_id") and f'(property "Reference" "{ref}"' in l)
        x0, y0 = map(float, re.search(r"\(at ([\d.]+) ([\d.]+)", lines[i]).groups())
        near = lambda l: (m := re.search(r"\(at ([\d.]+) ([\d.]+)", l)) and abs(float(m[1]) - x0) <= radius and abs(float(m[2]) - y0) <= radius
        group = [lines[i]] + [l for j, l in enumerate(lines) if j != i and near(l) and
                              (l.startswith('(symbol (lib_id "power:') or l.startswith(("(global_label", "(label")))]
        pts = [(float(m[2]), float(m[3])) for l in lines for m in POINT.finditer(l)]
        for dy in [25.4 * k for k in range(2, 40)]:  # first spot below the part with nothing within the group's box + 10 mm
            if not any(abs(px - x0) <= radius + 10 and abs(py - (y0 + dy)) <= radius + 10 for px, py in pts):
                break
        else:
            raise RuntimeError("no empty spot for the copy")
        out = []
        for l in group:
            l = POINT.sub(lambda m: f"({m[1]} {float(m[2]):g} {float(m[3]) + dy:g}", l)
            l = re.sub(r'\(uuid "[^"]+"\)', lambda _: f'(uuid "{uuid.uuid4()}")', l)
            l = l.replace(f'"{ref}"', f'"{new_ref}"')
            l = re.sub(r'"#PWR(\d+)"', r'"#PWRM\1"', l)
            out.append(l)
        return lines[:i + 1] + out + lines[i + 1:]
    edit(path, fn)


def rename_power_symbol(root, sheet, at, old, new):
    def fn(lines):
        hit = [i for i, l in enumerate(lines) if l.startswith(f'(symbol (lib_id "power:{old}") (at {at[0]} {at[1]} ')]
        assert len(hit) == 1, hit
        lines[hit[0]] = lines[hit[0]].replace(f'(property "Value" "{old}"', f'(property "Value" "{new}"', 1)
        return lines
    edit(os.path.join(root, SCH, sheet), fn)


def narrow_segment(root, net, width, start, new_width):
    """Set one board segment's width (the one of `net` and `width` starting nearest `start`)."""
    def fn(lines):
        blocks = []
        for i, l in enumerate(lines):
            if l == "\t(segment":
                end = next(j for j in range(i, len(lines)) if lines[j] == "\t)")
                body = "\n".join(lines[i:end])
                if f'(net "{net}")' in body and f"(width {width:g})" in body:
                    sx, sy = map(float, re.search(r"\(start ([\d.-]+) ([\d.-]+)\)", body).groups())
                    blocks.append(((sx - start[0]) ** 2 + (sy - start[1]) ** 2, i, end))
        _, i, end = min(blocks)
        for j in range(i, end):
            if lines[j].strip().startswith("(width "):
                lines[j] = lines[j].replace(f"(width {width:g})", f"(width {new_width:g})")
        return lines
    edit(os.path.join(root, PCB), fn)


def parity_mentions(root, ref):
    """DRC schematic-parity items naming `ref` (kicad-cli on a side-by-side copy)."""
    from app.kicad_runs import side_by_side
    with tempfile.TemporaryDirectory() as tmp:
        side_by_side(root, tmp, all_checks=False)
        out = os.path.join(tmp, "drc.json")
        subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--schematic-parity", "-o", out,
                        os.path.join(tmp, "mainboard.kicad_pcb")], capture_output=True)
        with open(out) as f:
            rep = json.load(f)
    return [f"{v['type']}: {'; '.join(i['description'] for i in v['items'])}" for v in rep["schematic_parity"]
            if any(re.search(rf"\b{re.escape(ref)}\b", i["description"]) for i in v["items"])]


# id, what, edit, rules that must catch it, subject (refs or nets), extra check
MUTATIONS = [
    ("1a", "remove decoupling cap C78 (U11.49 VDD) from schematic and board",
     lambda r: (drop_symbol(r, "C78"), drop_footprint(r, "C78")), {"decoupling"}, {"U11"}, None),
    ("1b", "remove decoupling cap C78 from the schematic only",
     lambda r: drop_symbol(r, "C78"), {"decoupling"}, {"U11"}, lambda r: parity_mentions(r, "C78")),
    ("2", "swap MCU_TX_CM5 / MCU_RX_CM5 labels at the MCU pins",
     lambda r: swap_labels(r, "mcu.kicad_sch", "MCU_TX_CM5", "MCU_RX_CM5", (200.66, 209.55)), {"uart_crossing"}, {"U11"}, None),
    ("3", "I2C_SDA pull-up R73 2.2k -> 100k", lambda r: set_value(r, "R73", "2.2k", "100k"), {"i2c_pullup"}, {"I2C_SDA"}, None),
    ("4", "second 24C32 (U99) on I2C with U12's straps (0x50)", lambda r: copy_group(r, "U12", "U99"), {"i2c_address"}, {"I2C_SDA"}, None),
    ("5", "rename the +3V3 power symbol at the U10/L4 output to +3V3_X",
     lambda r: rename_power_symbol(r, "power.kicad_sch", ("198.12", "683.26"), "+3V3", "+3V3_X"),
     {"rail_source", "single_pin_net", "floating_input"}, {"+3V3", "+3V3_X"}, None),
    ("6", "narrow a 2.0 mm BRK_M brake-current segment to 0.3 mm (the +24V_HTR bus is all pours: no track to narrow)",
     lambda r: narrow_segment(r, "BRK_M", 2.0, (13.355, 82.3625), 0.3), {"track_current"}, {"BRK_M"}, None),
]


def run_rules(root):
    from app.ingest.model import build_model
    from app.rules import engine
    from app.rules.engine import Context
    with open(os.path.join(root, "docs/schematic-reference/schematic-reference.json"), encoding="utf-8") as f:
        ref = json.load(f)
    return engine.run(Context(model=build_model(root), ref=ref, run_id="mutation", root=root))


def touching(results, rules, subject):
    return [r for r in results if r.rule_id in rules and (set(r.refs) | set(r.nets)) & subject]


WOULD_FAIL = "NEEDS-REVIEW (would fail)"


def grade(r):
    """FAIL > NEEDS-REVIEW that would fail once its limit is established > NEEDS-REVIEW."""
    if r.status == "FAIL":
        return "FAIL"
    if r.status == "NEEDS-REVIEW" and "would fail" in r.message:
        return WOULD_FAIL
    return r.status


def judge(base, mut, rules, subject):
    b = collections.Counter(grade(r) for r in touching(base, rules, subject))
    m = collections.Counter(grade(r) for r in touching(mut, rules, subject))
    level = next((g for g in ("FAIL", WOULD_FAIL, "NEEDS-REVIEW") if m[g] > b[g]), None)
    seen = {(r.fingerprint, grade(r)) for r in base}  # evidence: only results the mutation produced
    new = [r for r in touching(mut, rules, subject) if grade(r) == level and (r.fingerprint, grade(r)) not in seen][:3] if level else []
    return level, [r.message[:200] for r in new]


def run_all(only=None, src=DESIGN_SOURCE):
    base = run_rules(src)
    base_fails = {r.fingerprint for r in base if r.status == "FAIL"}
    rows = []
    for mid, what, mutate, rules, subject, extra in MUTATIONS:
        if only and mid not in only:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            copy_design(src, tmp)
            mutate(tmp)
            res = run_rules(tmp)
            level, why = judge(base, res, rules, subject)
            ex = extra(tmp) if extra else None
        baseline_fp = [r.message[:120] for r in touching(base, rules, subject) if r.status == "FAIL"]
        rows.append({"id": mid, "mutation": what, "rules": sorted(rules), "caught": level, "evidence": why,
                     "baseline_fail_on_subject": baseline_fp, "extra": ex,
                     "collateral_new_fails": [r.message[:120] for r in res if r.status == "FAIL" and r.fingerprint not in base_fails
                                              and r.rule_id not in rules][:5]})
    return rows


def table(rows):
    out = ["| # | Mutation | Caught by | Level | Evidence |", "|---|---|---|---|---|"]
    for r in rows:
        ev = (r["evidence"][:1] or ["-"])[0] + (f" · parity: {r['extra'][0][:80]}" if r["extra"] else "")
        out.append(f"| {r['id']} | {r['mutation']} | {', '.join(r['rules'])} | {r['caught'] or 'MISSED'} | {ev} |")
    caught = [r for r in rows if r["caught"]]
    out.append(f"\nCaught {len(caught)}/{len(rows)} ({sum(r['caught'] == 'FAIL' for r in rows)} as FAIL, "
               f"{sum(r['caught'] == WOULD_FAIL for r in rows)} as NEEDS-REVIEW that would fail once its limit is cited, "
               f"{sum(r['caught'] == 'NEEDS-REVIEW' for r in rows)} as NEEDS-REVIEW). Baseline FAILs on a mutated subject: "
               f"{sum(bool(r['baseline_fail_on_subject']) for r in rows)}.")
    return "\n".join(out)


if __name__ == "__main__":
    rows = run_all(only=set(sys.argv[1:]) or None)
    md = table(rows)
    print(md)
    out = os.path.join(DATA_DIR, "reports", "mutations", f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "mutations.json"), "w") as f:
        json.dump(rows, f, indent=2)
    with open(os.path.join(out, "mutations.md"), "w") as f:
        f.write(md + "\n")
    print(f"stored in {out}")
