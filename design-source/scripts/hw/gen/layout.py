"""Automatic readable layout for one sheet.

Style: every multi-pin part ("anchor") sits in its own cell. Each pin's net runs out on a horizontal lane; two-terminal parts on
that net are drawn on the lane with real wires: parts to a supply rail hang off the lane ending in a power symbol, one series part
continues in line. Supply rails are power symbols. Every net keeps one global label so net names are unchanged and cross-sheet
connections stay searchable. Parts placed explicitly by a sheet module (part.at set by hand) are left alone.
"""
import re
M = {0: (1, 0, 0, -1), 90: (0, -1, -1, 0), 180: (-1, 0, 0, 1), 270: (0, 1, 1, 0)}   # symbol (y up) -> sheet (y down), KiCad rotations
G = 1.27
LANE, LABELZONE, SHUNT_PITCH = 33.02, 27.94, 10.16

def is_rail(n): return n is not None and (n == "GND" or n.startswith("+") or n in ("VMOT", "VDDA", "CM5_3V3"))
def tx(rot, x, y):
    a, b, c, d = M[rot]; return (a * x + b * y, c * x + d * y)
def snap(v): return round(round(v / G) * G, 4)

class Cell:
    def __init__(self):
        self.parts, self.wires, self.juncs, self.labels, self.pwrs, self.done = {}, [], [], [], [], set()
    def wire(self, *pts):
        for a, b in zip(pts, pts[1:]):
            if a != b: self.wires.append((a, b))
    def bbox(self, pinpos):
        xs, ys = [], []
        for (a, b) in self.wires: xs += [a[0], b[0]]; ys += [a[1], b[1]]
        for (n, x, y, ang) in self.labels:
            L = 2.5 + 1.05 * len(n); dx, dy = {0: (L, 0), 180: (-L, 0), 90: (0, -L), 270: (0, L)}[ang]
            xs += [x, x + dx]; ys += [y, y + dy]
        for (n, x, y, r) in self.pwrs: xs += [x - 5, x + 5]; ys += [y - 5, y + 5]
        for p, (x, y, r) in self.parts.items():
            for q in p.sd.pins:
                dx, dy = tx(r, q[3], q[4]); xs.append(x + dx); ys.append(y + dy)
            xs += [x - 4, x + 9]; ys += [y - 5, y + 5]
        return min(xs), min(ys), max(xs), max(ys)

def two_terminal(p):
    return len(p.sd.pins) == 2 and (p.sd.pins[0][5] - p.sd.pins[1][5]) % 360 == 180 and not p.ref.startswith("#")

def place2(cell, part, trunk_pin, at, direction):
    """Place a two-terminal part so its trunk-side pin sits at `at` and the body extends along `direction`. Returns the far pin point."""
    pt = next(q for q in part.sd.pins if q[1] == trunk_pin); pf = next(q for q in part.sd.pins if q[1] != trunk_pin)
    for r in (0, 90, 180, 270):
        a = tx(r, pt[3], pt[4]); b = tx(r, pf[3], pf[4]); v = (b[0] - a[0], b[1] - a[1]); n = (v[0] ** 2 + v[1] ** 2) ** 0.5
        if abs(v[0] / n - direction[0]) < 1e-6 and abs(v[1] / n - direction[1]) < 1e-6:
            cell.parts[part] = (snap(at[0] - a[0]), snap(at[1] - a[1]), r)
            return (snap(at[0] + v[0]), snap(at[1] + v[1]))
    raise ValueError(part.ref)

def layout_sheet(sheet):
    """Returns list of cells with absolute coordinates applied to parts (p.at, p.rot) and drawing primitives, plus page size."""
    parts = [p for p in sheet.parts if not getattr(p, "manual", False)]
    sats = [p for p in parts if two_terminal(p)]
    anchors = [p for p in parts if not two_terminal(p)]
    netparts = {}                                   # net -> [(part, pin)]
    for p in sats:
        for q in p.sd.pins: netparts.setdefault(p.conn[q[1]], []).append((p, q[1]))
    owner = {}                                      # net -> (anchor, pin number): first side pin on the net
    for a in anchors:
        for q in a.sd.pins:
            n = a.conn.get(q[1])
            if n and not is_rail(n) and q[5] in (0, 180) and n not in owner and n in netparts: owner[n] = (a, q[1])
    used = set(); cells = []

    def trunk(cell, net, start, sgn, depth=0):
        """Draw net `net` as a lane from `start` going in x direction sgn; attach its unused two-terminal parts. Returns end x."""
        x, y = start; cand = [(p, pin) for (p, pin) in netparts.get(net, []) if p not in used]
        shunts, series = [], []
        for p, pin in cand:
            other = next(p.conn[q[1]] for q in p.sd.pins if q[1] != pin)
            (shunts if is_rail(other) else series).append((p, pin, other))
        inline = None
        if series:
            series.sort(key=lambda t: (t[2] in owner, len(netparts.get(t[2], []))))
            inline = series.pop(0)
        cur = x
        slots = [("label", None)] + [("shunt", t) for t in shunts] + [("branch", t) for t in series]
        if not inline and not shunts and not series: slots = []
        for kind, t in slots:
            cur = snap(cur + sgn * SHUNT_PITCH)
            if kind == "label":
                cell.wire((cur, y), (cur, snap(y - 2.54))); cell.labels.append((net, cur, snap(y - 2.54), 90)); cell.juncs.append((cur, y)); continue
            p, pin, other = t; used.add(p)
            up = kind == "shunt" and other != "GND"
            d = (0, -1) if up else (0, 1)
            a = (cur, snap(y + d[1] * 2.54)); cell.wire((cur, y), a); cell.juncs.append((cur, y))
            far = place2(cell, p, pin, a, d)
            if kind == "shunt": cell.pwrs.append((other, far[0], far[1], d))
            else: cell.labels.append((other, far[0], far[1], 270))
        if inline:
            p, pin, other = inline; used.add(p)
            a = (snap(cur + sgn * SHUNT_PITCH), y); cell.wire((x, y), a)
            far = place2(cell, p, pin, a, (sgn, 0))
            if other not in owner and depth < 4 and any(pp not in used for pp, _ in netparts.get(other, [])):
                return trunk(cell, other, far, sgn, depth + 1)
            e = (snap(far[0] + sgn * 2.54), y); cell.wire(far, e); cell.labels.append((other, e[0], y, 0 if sgn > 0 else 180)); return e[0]
        if slots:
            cell.wire((x, y), (cur, y)); cell.juncs.remove((cur, y)); return cur            # lane ends at its last attachment
        e = (snap(x + sgn * 2.54), y); cell.wire((x, y), e); cell.labels.append((net, e[0], y, 0 if sgn > 0 else 180))   # nothing left to attach
        return e[0]

    for a in anchors:
        for u in a.sd.units:                            # one cell per unit, so lanes of one unit never run into the next
            cell = Cell(); cell.parts[a] = None; cell.anchor = a; cells.append(cell)
            x0, y0, x1, y1 = a.sd.ubox[u]; a_at = (0.0, 0.0)
            cell.unit_at = {u: a_at}
            for side, ang in (("L", 0), ("R", 180)):
                sgn = -1 if side == "L" else 1
                pins = sorted([q for q in a.sd.pins if q[0] == u and q[5] == ang], key=lambda q: -q[4])
                tp = [q for q in pins if owner.get(a.conn.get(q[1])) == (a, q[1]) and any(pp not in used for pp, _ in netparts[a.conn[q[1]]])]
                if not tp: continue
                ys = [snap(a_at[1] - q[4]) for q in tp]; mid = sum(ys) / len(ys)
                lanes = [snap(mid + (i - (len(tp) - 1) / 2) * LANE) for i in range(len(tp))]
                upj = [i for i in range(len(tp)) if lanes[i] < ys[i]]; dnj = [i for i in range(len(tp)) if lanes[i] > ys[i]]
                jog = {i: k for k, i in enumerate(upj)}; jog.update({i: k for k, i in enumerate(reversed(dnj))})
                nj = max(len(upj), len(dnj))
                for i, q in enumerate(tp):
                    px = snap(a_at[0] + q[3]); py = ys[i]
                    jx = snap(px + sgn * (LABELZONE + 2.54 * (1 + jog.get(i, 0)))); sx = snap(px + sgn * (LABELZONE + 2.54 * (nj + 2)))
                    if lanes[i] == py: cell.wire((px, py), (sx, py))
                    else: cell.wire((px, py), (jx, py), (jx, lanes[i]), (sx, lanes[i]))
                    cell.done.add((a, q[1]))
                    trunk(cell, a.conn[q[1]], (sx, lanes[i]), sgn)
    # two-terminal parts between two rails (decoupling, bulk): a row under the anchor created just before them
    last = None; rows = {}
    for p in sheet.parts:
        if p in anchors and not p.ref.startswith(("#", "TP")): last = p
        elif p in sats and p not in used and all(is_rail(p.conn[q[1]]) for q in p.sd.pins): rows.setdefault(last, []).append(p); used.add(p)
    for anc, ps in rows.items():
        cell = Cell(); cell.anchor = None; cell.below = anc; cells.append(cell)
        for i, p in enumerate(ps):
            x = snap(i * SHUNT_PITCH)
            hi, lo = (p.sd.pins[0], p.sd.pins[1])
            if p.conn[hi[1]] == "GND": hi, lo = lo, hi
            far = place2(cell, p, hi[1], (x, 0.0), (0, 1))
            cell.pwrs.append((p.conn[hi[1]], x, 0.0, (0, -1))); cell.pwrs.append((p.conn[lo[1]], far[0], far[1], (0, 1)))
    # leftovers: chains that start at a rail (e.g. rail -> R -> LED -> GND) or hang between labels
    for p in sats:
        if p in used: continue
        cell = Cell(); cell.anchor = None; cells.append(cell); used.add(p)
        q1, q2 = p.sd.pins; n1, n2 = p.conn[q1[1]], p.conn[q2[1]]
        if is_rail(n2) and not is_rail(n1): q1, q2, n1, n2 = q2, q1, n2, n1
        far = place2(cell, p, q1[1], (0.0, 0.0), (1, 0))
        if is_rail(n1): cell.pwrs.append((n1, 0.0, 0.0, (0, -1) if n1 != "GND" else (0, 1)))
        else: cell.wire((0.0, 0.0), (-2.54, 0.0)); cell.labels.append((n1, -2.54, 0.0, 180))
        if n2 not in owner and any(pp not in used for pp, _ in netparts.get(n2, [])): trunk(cell, n2, far, 1)
        elif is_rail(n2): cell.pwrs.append((n2, far[0], far[1], (0, 1) if n2 == "GND" else (0, -1)))
        else: cell.wire(far, (snap(far[0] + 2.54), far[1])); cell.labels.append((n2, snap(far[0] + 2.54), far[1], 0))
    return cells
