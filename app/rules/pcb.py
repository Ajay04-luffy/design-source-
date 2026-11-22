"""track_current: the narrowest section of each high-current net along its current path, ported from the designer's
scripts/hw/v2/tools/hc_check.py. Per layer, merge the net's filled pours, tracks and power-path terminal pads; erode by
W/2 (inner layers by W: half-weight copper must be twice as wide); all terminals must stay on one connected piece
(via clusters join layers). Binary search gives the narrowest W. Requirement: schematic-reference.json current_rules
(sized for 1 oz outer copper, the owner's assumption). F and B in parallel (>= 6 vias) may be summed, as in hc_check.

IPC-2152 chart data is not in the repo: the requirement is the design's own cited current table. Copper weights are
assumptions, so the engine needs a 30 % margin for a PASS; anything uncertain is NEEDS-REVIEW, never PASS."""
import collections
import math
import re

from shapely.geometry import LineString, Point, Polygon, box
from shapely.affinity import rotate as srotate, translate
from shapely.ops import unary_union

from app.core.evidence import Evidence, cap
from app.rules import data
from app.rules.engine import Result, method

OUTER = ("F.Cu", "B.Cu")
GEOM_TOL_MM = 0.1  # pads are modelled as plain rectangles: results this close to the need are not decided here
INNER_SIGNAL = ("In2.Cu", "In3.Cu", "In5.Cu")


def pad_poly(p):
    r = box(-p["w"] / 2, -p["h"] / 2, p["w"] / 2, p["h"] / 2)
    return translate(srotate(r, -p["angle"], origin=(0, 0)), p["x"], p["y"])  # KiCad angles: CCW on a y-down board


def on_layer(p, layer):
    ls = p["layers"]
    return layer in ls or "*.Cu" in ls or (p["kind"] == "thru_hole" and any("*" in x for x in ls))


class NetCopper:
    def __init__(self, m, net, terminals, small, fine):
        self.m, self.net, self.terms, self.small, self.fine = m, net, terminals, small, fine
        tracks = [t for t in m.tracks if t["net"] == net]
        layers = list(OUTER) + [L for L in INNER_SIGNAL if any(z["net"] == net and z["layer"] == L for z in m.zones)
                                or any(t["layer"] == L and (t["width"] >= 1.0 or small) for t in tracks)]
        self.cu = {}
        for L in layers:
            parts = [Polygon(z["polygon"]).buffer(0) for z in m.zones if z["net"] == net and z["layer"] == L and len(z["polygon"]) >= 3]
            parts += [LineString([(t["x1"], t["y1"]), (t["x2"], t["y2"])]).buffer(t["width"] / 2) for t in tracks if t["layer"] == L]
            parts += [pad_poly(p) for g in terminals.values() for p in g if on_layer(p, L)]
            self.cu[L] = unary_union(parts) if parts else None
        vs = [v for v in m.vias if v["net"] == net]
        groups = []
        for v in vs:
            g = next((g for g in groups if any(math.hypot(v["x"] - w["x"], v["y"] - w["y"]) < 1.6 for w in g)), None)
            (g.append(v) if g is not None else groups.append([v]))
        self.via_groups = [g for g in groups if len(g) >= (1 if small else 3)]
        self.n_vias = len(vs)

    def connected(self, w):
        par = {}

        def f(a):
            while par.setdefault(a, a) != a:
                a = par[a]
            return a

        er = {}
        for L, g in self.cu.items():
            if g is None:
                continue
            k = 1.0 if L in OUTER else 2.0  # inner copper is half as thick: twice the width
            e = g.buffer(-k * w / 2)
            er[L] = list(e.geoms) if hasattr(e, "geoms") else ([e] if not e.is_empty else [])

        def touch(L, x, y, r):
            c = Point(x, y).buffer(w / 2 + r)
            return [(L, i) for i, piece in enumerate(er.get(L, [])) if piece.intersects(c)]

        for g in self.via_groups:
            hits = [h for L in er for v in g for h in touch(L, v["x"], v["y"], 0.3)]
            for h in hits[1:]:
                par[f(h)] = f(hits[0])
        roots = []
        for ref, pads in self.terms.items():
            hits = [h for p in pads for L in er if on_layer(p, L)
                    for h in touch(L, p["x"], p["y"], max(p["w"], p["h"]) / 2 + (self.fine.get(ref, 0) if self.net == "CM5_3V3" else 0))]
            if not hits:
                return False
            for h in hits[1:]:
                par[f(h)] = f(hits[0])
            roots.append(hits[0])
        return len({f(r) for r in roots}) == 1

    def narrowest(self):
        if not self.connected(0.02):  # below hc_check's 0.1 start, so 0.15 mm inner tracks still show their real width
            return 0.0
        lo, hi = 0.02, 8.0
        while hi - lo > 0.02:
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if self.connected(mid) else (lo, mid)
        return round(lo, 2)

    def layer_width(self, L):
        """Narrowest section on one layer alone (for the F + B parallel case)."""
        terms = [(p["x"], p["y"]) for g in self.terms.values() for p in g if on_layer(p, L)] + \
                [(v["x"], v["y"]) for g in self.via_groups for v in g]
        g0 = self.cu.get(L)
        if g0 is None or len(terms) < 2:
            return 0.0

        def ok(w):
            e = g0.buffer(-w / 2)
            pieces = list(e.geoms) if hasattr(e, "geoms") else ([e] if not e.is_empty else [])
            hit = [{i for i, pc in enumerate(pieces) if pc.intersects(Point(x, y).buffer(w / 2 + 0.6))} for x, y in terms]
            return all(hit) and bool(set.intersection(*hit))
        lo, hi = 0.0, 10.0
        while hi - lo > 0.05:
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if ok(mid) else (lo, mid)
        return round(lo, 2)


def terminals(m, net, cfg):
    sel = cfg["selected"].get(net)
    groups = collections.defaultdict(list)
    for key, p in m.pads.items():
        if p["net"] != net:
            continue
        ref = key.split(".")[0]
        if sel:
            ok = re.match(sel, key)
        else:
            fpn = p["footprint"].split(":")[-1]
            ok = (any(k in fpn for k in cfg["term_footprints"]) and not any(k in fpn for k in cfg["term_exclude"])
                  and not ref.startswith("TP"))
        if ok:
            groups[ref].append(p)
    return groups


@method("pcb:track_current")
def track_current(ctx, rule):
    m, out = ctx.model, []
    cfg = data.load("current_paths.yaml")
    small = re.compile(cfg["small_nets"])
    est = ["ESTIMATE: outer copper 1 oz (owner's assumption for all current calculations; no fab stackup yet)",
           "ESTIMATE: inner copper 0.5 oz (unknown until data/stackup.yaml exists)"]
    stack = Evidence(label="DATASHEET-CITED", file="docs/Board-Stackup.md", section="Board-Stackup.md",
                     excerpt="Copper: 1 oz outer was assumed in all current calculations.")
    for cr in ctx.ref["current_rules"]:
        rx, need = re.compile(cr["net_regex"]), cr["min_width_outer_mm"]
        rule_ev = Evidence(label="DATASHEET-CITED", file="docs/schematic-reference/schematic-reference.json", section="current_rules",
                           excerpt=cap(f"{cr['family']}"))
        for net in sorted(n for n in m.nets if rx.search(n)):
            terms = terminals(m, net, cfg)
            if len(terms) < 2:
                continue
            nc = NetCopper(m, net, terms, bool(small.search(net)), cfg["fine_terminal_mm"])
            w = nc.narrowest()
            ok = nc.connected(need - 0.001)
            parallel = None
            if w > 0 and not ok and nc.n_vias >= 6:
                f_, b_ = nc.layer_width("F.Cu"), nc.layer_width("B.Cu")
                if f_ > 0 and b_ > 0 and f_ + b_ >= need:
                    parallel = (f_, b_)
            ev = [ctx.tool(f"board: {net} terminals {', '.join(sorted(terms))[:120]}; narrowest section {w} mm"
                           + (f"; F {parallel[0]} + B {parallel[1]} in parallel" if parallel else "")), rule_ev, stack,
                  Evidence(label="DATASHEET-CITED", file="scripts/hw/v2/tools/hc_check.py", section="method (ported)",
                           excerpt="erode it by W/2 and test whether every terminal (the pads of one part on that net count as one terminal) still touches one single connected piece")]
            eff = (parallel[0] + parallel[1]) if parallel else w
            mg = (eff - need) / need
            detail = {"narrowest_mm": w, "need_mm": need, "terminals": sorted(terms), "parallel": parallel, "family": cr["family"]}
            head = f"{net} ({cr['family']}): narrowest section {w} mm" + (f" (F {parallel[0]} + B {parallel[1]} in parallel)" if parallel else "")
            if w == 0:
                out.append(Result(rule.id, "FAIL", f"{head}: its current-path terminals are not joined by copper (an open link?)", nets=[net],
                                  refs=sorted(terms), evidence=ev, estimates=est, detail=detail, fix=f"connect the {net} terminals"))
            elif not (ok or parallel) and need - GEOM_TOL_MM < eff:
                out.append(Result(rule.id, "NEEDS-REVIEW", f"{head} vs required {need:g} mm: within this port's {GEOM_TOL_MM} mm "
                                  "geometry tolerance (pad shapes approximated), so not decided here", nets=[net], refs=sorted(terms),
                                  evidence=ev, estimates=est, margin=round(mg, 4), detail=detail))
            elif ok or parallel:
                out.append(Result(rule.id, "PASS", f"{head} vs required {need:g} mm; margin {mg:.0%}", nets=[net], refs=sorted(terms),
                                  evidence=ev, estimates=est, margin=round(mg, 4), detail=detail))
            else:
                out.append(Result(rule.id, "FAIL", f"{head} is below the required {need:g} mm", nets=[net], refs=sorted(terms),
                                  evidence=ev, estimates=est, margin=round(mg, 4), detail=detail,
                                  fix=f"widen the narrowest {net} section to at least {need:g} mm (or {2 * need:g} mm on inner layers)"))
    return out
