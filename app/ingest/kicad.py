"""Deep reads of KiCad 10 files with a minimal s-expression parser (ported from scripts/phase0/inventory.py)."""
import glob
import os
import re

TOK = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def sexp(text):
    stack, cur = [], []
    for m in TOK.finditer(text):
        if m.group(1):
            stack.append(cur)
            cur = []
        elif m.group(2):
            done, cur = cur, stack.pop()
            cur.append(done)
        elif m.group(3) is not None:
            cur.append(m.group(3).replace('\\"', '"').replace("\\\\", "\\"))
        else:
            cur.append(m.group(4))
    return cur[0]


def kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def kid(node, name):
    k = kids(node, name)
    return k[0] if k else None


def prop(node, name):
    for p in kids(node, "property"):
        if p[1] == name:
            return p[2]


def read(path):
    with open(path, encoding="utf-8") as f:
        return sexp(f.read())


def parse_netlist(path):
    """KiCad netlist export -> (comps {ref: {value, fp, sheet}}, nets {name: [ref.pin]}, sheets [{number, name, file}])."""
    net = read(path)
    comps = {}
    for c in kids(kid(net, "components"), "comp"):
        comps[kid(c, "ref")[1]] = {"value": kid(c, "value")[1], "fp": (kid(c, "footprint") or [None, ""])[1],
                                   "sheet": kid(kid(c, "sheetpath"), "names")[1]}
    nets = {kid(n, "name")[1]: sorted(f"{kid(x, 'ref')[1]}.{kid(x, 'pin')[1]}" for x in kids(n, "node"))
            for n in kids(kid(net, "nets"), "net")}
    sheets = []
    for s in kids(kid(net, "design"), "sheet"):
        tb = kid(s, "title_block")
        sheets.append({"number": kid(s, "number")[1], "name": kid(s, "name")[1], "file": kid(tb, "source")[1]})
    return comps, nets, sheets


def parse_schematics(folder):
    """All .kicad_sch in a folder -> {ref: {value, fp, file}} (power symbols '#...' skipped)."""
    syms = {}
    for f in sorted(glob.glob(os.path.join(folder, "*.kicad_sch"))):
        for sym in kids(read(f), "symbol"):
            r = prop(sym, "Reference")
            if r and not r.startswith("#"):
                syms[r] = {"value": prop(sym, "Value"), "fp": prop(sym, "Footprint") or "", "file": os.path.basename(f)}
    return syms


def parse_pcb(path):
    """Board -> (footprints {ref: {value, fp}}, pad nets {ref.pad: net|None}, has_stackup)."""
    pcb = read(path)
    fps, pad_net = {}, {}
    for fp in kids(pcb, "footprint"):
        r = prop(fp, "Reference")
        fps[r] = {"value": prop(fp, "Value"), "fp": fp[1]}
        for pad in kids(fp, "pad"):
            n = kid(pad, "net")
            # KiCad 10 pads carry (net "name"); older files carry (net <code> "name")
            pad_net[f"{r}.{pad[1]}"] = n[-1] if n else None
    return fps, pad_net, kid(kid(pcb, "setup") or [], "stackup") is not None
