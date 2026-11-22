"""Syntax-only translation of PSpice vendor models for ngspice (standard library only; runs on the host after
scripts/fetch-models.sh). Every number stays the same text; no TI model text is committed.

Rule (the only one needed so far, found on the TPS2493 model, 22 Nov 2026):
  PSpice  `Gname n+ n- TABLE { expr } ( (x1,y1) ... (xN,yN) )`   (also E sources, with or without '=')
  is piecewise-linear and clamps to y1 / yN outside [x1, xN]. ngspice's TABLE smooths the corners (on the TPS2493
  gate table: -4.0 mA where PSpice gives +22 uA), so it becomes
  ngspice `Bname n+ n- I = pwl(max(min(expr, xN), x1), x1, y1, ..., xN, yN)`   (V = for E sources)
  which is exact; the clamp reuses the table's own end points.
PWRS(x, n) needs no rule: ngspice's pwrs() is PSpice's sign-preserving power.

    python3 app/sim/translate.py            translates every model listed in TRANSLATE that has been fetched
"""
import difflib
import os
import re
import sys

TRANSLATE = {"TPS2493": "model_translated.lib"}  # model dir -> output file (beside model.lib)
NUM = re.compile(r"(?<![\w.])[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?(?:meg|MEG|[fpnumkgtFPNUMKGT])?(?![\w.])")
PAIR = re.compile(r"\(\s*([^,()\s]+)\s*,\s*([^,()\s]+)\s*\)")
HEAD = re.compile(r"^([EG])(\S*)\s+(\S+)\s+(\S+)\s+TABLE\s*\{(.*?)\}\s*=?\s*(.*)$", re.I | re.S)


def statements(lines):
    """Group a netlist into statements: a line plus its '+' continuation lines -> [(first index, [lines])]."""
    out = []
    for i, line in enumerate(lines):
        if line.lstrip().startswith("+") and out:
            out[-1][1].append(line)
        else:
            out.append((i, [line]))
    return out


def value(tok):
    """Numeric value of a SPICE number token (for the ascending-order check only)."""
    m = re.match(r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(meg|[fpnumkgt])?$", tok, re.I)
    scale = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "g": 1e9, "t": 1e12, "meg": 1e6}
    return float(m.group(1)) * scale.get((m.group(2) or "").lower(), 1.0)


def translate_statement(text):
    """A TABLE statement (joined) -> the ngspice B-source line, or None if it isn't one."""
    m = HEAD.match(text)
    if not m:
        return None
    kind, name, np_, nn, expr, rest = m.groups()
    pairs = PAIR.findall(rest)
    if len(pairs) < 2:
        raise ValueError(f"TABLE with fewer than two points: {text[:80]}")
    xs = [value(x) for x, _ in pairs]
    if xs != sorted(xs):
        raise ValueError(f"TABLE x values not ascending: {text[:80]}")
    flat = ", ".join(f"{x}, {y}" for x, y in pairs)
    q = "I" if kind.upper() == "G" else "V"
    return f"B{kind}{name} {np_} {nn} {q} = pwl(max(min({expr.strip()}, {pairs[-1][0]}), {pairs[0][0]}), {flat})"


def translate_text(src):
    """-> (translated text, [(original statement, translation)])."""
    lines = src.split("\n")
    out, changes = [], []
    for _, group in statements(lines):
        joined = " ".join(l.lstrip("+").strip() if k else l.strip() for k, l in enumerate(group))
        new = translate_statement(joined) if re.search(r"\bTABLE\b", joined, re.I) and re.match(r"^[EG]", joined, re.I) else None
        if new:
            out.append(new)
            changes.append((joined, new))
        else:
            out.extend(group)
    return "\n".join(out), changes


def numbers(text):
    return NUM.findall(text)


def main(models_dir):
    done = 0
    for d, out_name in TRANSLATE.items():
        src_path = os.path.join(models_dir, d, "model.lib")
        if not os.path.exists(src_path):
            print(f"skip     {d}: not fetched")
            continue
        with open(src_path, encoding="latin-1") as f:
            src = f.read()
        dst, changes = translate_text(src)
        with open(os.path.join(models_dir, d, out_name), "w", encoding="latin-1") as f:
            f.write(dst)
        diff = difflib.unified_diff(src.split("\n"), dst.split("\n"), "model.lib", out_name, lineterm="")
        with open(os.path.join(models_dir, d, "translation.diff"), "w", encoding="latin-1") as f:
            f.write("\n".join(diff) + "\n")
        print(f"OK       {d}: {len(changes)} TABLE statement(s) -> B-source pwl; diff in {d}/translation.diff")
        done += 1
    return done


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "..", "data", "models"))
