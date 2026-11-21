"""Measure the narrowest section of every high-current net on the filled copper (Phase B acceptance). KiCad Python:
    hc_check.py board.kicad_pcb [net_regex]
Method: per outer layer, merge the net's copper (filled zones + tracks + pads), erode it by W/2 and test whether every terminal
(the pads of one part on that net count as one terminal) still touches one single connected piece. The largest W for which this
holds is the narrowest section any current path between the terminals must pass. Through-hole pads are terminals on both layers.
Required widths: docs/Layout-Handoff.md section 4 (outer 1 oz, about 10 C rise; first estimates), plus the rails added in v2."""
import sys, re, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM, mm = pcbnew.ToMM, pcbnew.FromMM; ONLY = re.compile(sys.argv[2]) if len(sys.argv) > 2 else None
NEED = [(r"^(VIN|VMOT)_(RAW|F|P|S)$", 6.0, "supply input chain 15 A"), (r"^\+24V_HTR$", 6.0, "heater bus 16 A"), (r"^HE\d_[PN]$", 3.5, "heater output 8 A"),
        (r"^\+24V_CAN(_SW)?$", 2.0, "toolhead supply 5 A"), (r"^BRK_[RM]$", 2.0, "brake 5.4 A"), (r"^B\w+_SW$", 2.0, "converter switch node 5 A"),
        (r"^\+12V_FAN$|^FAN\d_N$", 1.2, "fans 3 A"), (r"^M\d+_O[AB][12]$", 2.0, "motor output 4.6 A"), (r"^M\d+_RS[AB]$", 2.0, "motor sense 4.6 A"),
        (r"^\+5V_CM5$", 2.0, "compute module 5 A"), (r"^\+5V$", 1.2, "+5V rail 3 A"), (r"^\+12V$", 1.2, "+12V rail 3 A"),
        # R2 pre-step: smaller supplies, need = about 0.4 mm per A on outer 1 oz (the ratio of the families above: 3 A 1.2, 5 A 2.0),
        # rounded up; the current is the rating of the part that limits it in the schematic
        (r"^USBA\d_VBUS$", 0.5, "USB-A VBUS 1.1 A (F13/F14 PTC 1.1 A hold)"), (r"^VBUS_C$", 0.4, "USB-C VBUS 1 A (D18 SS14 1 A)"),
        (r"^\+5V_IO$", 0.3, "+5V_IO 0.75 A (F8 PTC 750 mA)"), (r"^CM5_3V3$", 0.25, "CM5_3V3 0.6 A (F16 + F17 0.5 A each, module budget)")]
def need(n):
    for p, w, f in NEED:
        if re.search(p, n): return w, f
    return None
TERM = ("TO-263", "SO-8FL", "TDSON", "R_2512", "PowerDI", "FXL", "SRN8040", "D_SMC", "D_SMA", "FuseHolder", "Fuse_Littelfuse", "Fuse_2920",
        "KF128", "Micro-Fit", "PowerPAD", "SOT-583", "JST_XH", "SOT-23", "DF40", "USB_A", "HDMI", "PinHeader")
def term(p):                                                     # DC current path terminals only (not decoupling/bulk capacitors, sense filters, LEDs, controller pins)
    f = p.GetParentFootprint().GetFPID().GetLibItemName().wx_str() if hasattr(p.GetParentFootprint().GetFPID().GetLibItemName(), "wx_str") else str(p.GetParentFootprint().GetFPID().GetLibItemName())
    return any(k in f for k in TERM) and "SOT-23-" not in f and "TSOT" not in f and "SOT-583" not in f and not p.GetParentFootprint().GetReference().startswith("TP")
SEL = {"+12V": r"^(L1\.2|F7\.1)$", "+12V_FAN": r"^(F7\.2|J2[0-6]\.2)$", "+5V": r"^(L2\.2|F8\.1|F10\.1|F11\.1|F13\.1|F14\.1|D17\.2)$",
       "+5V_CM5": r"^(L3\.2|J57\.(77|79|81|83|85|87))$", "BRK_M": r"^(R4[0-3]\.[12])$", "BRK_R": r"^(R4[23]\.2|Q8\.5)$"}     # same terminals as hc_jobs.py
SEL.update({f"FAN{i}_N": r"^(Q9\d\.3|J2\d\.1)$" for i in range(1, 7)})
SEL.update({"USBA1_VBUS": r"^(F13\.2|J55\.1)$", "USBA2_VBUS": r"^(F14\.2|J56\.1)$", "VBUS_C": r"^(J54\.(A4|A9|B4|B9)|D18\.2)$",
            "+5V_IO": r"^(F8\.2|J\d+\.\d+|JP1\.\d+)$", "CM5_3V3": r"^(J57\.(78|84|86)|F16\.1|F17\.1)$"})
SMALL = re.compile(r"^(USBA\d_VBUS|VBUS_C|\+5V_IO|CM5_3V3)$")     # small-current families: every inner track counts, single vias join layers
FINE = {"J57": 2.0}        # 0.4 mm-pitch socket pins: the agreed 0.15 mm zone (2 mm) counts as part of the terminal (R1c width rule)
fine_r = lambda p: mm(FINE.get(p.GetParentFootprint().GetReference(), 0.0)) if p.GetNetname() == "CM5_3V3" else 0   # CM5_3V3 only (R2-1 review)
pads = collections.defaultdict(list); vias = collections.defaultdict(list)
for p in b.GetPads():
    n = p.GetNetname()
    if not n or not need(n): continue
    if n in SEL: ok = re.match(SEL[n], f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}")
    else: ok = term(p)
    if ok: pads[n].append(p)
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T and need(t.GetNetname()): vias[t.GetNetname()].append(t)
class VT:                                                        # a cluster of >= 3 vias = a layer change; acts as a terminal on each layer
    def __init__(s, vs): s.vs = vs
    def GetPosition(s): return s.vs[0].GetPosition()
def via_terms(net):
    vs = vias[net]; groups = []
    for v in vs:
        g = next((g for g in groups if any((v.GetPosition() - w.GetPosition()).EuclideanNorm() < mm(1.6) for w in g)), None)
        (g.append(v) if g is not None else groups.append([v]))
    return [g for g in groups if len(g) >= (1 if SMALL.match(net) else 3)]   # <= 1.1 A: one 0.5 / 0.3 mm via carries it
def copper(net, layer):
    s = pcbnew.SHAPE_POLY_SET()
    for z in b.Zones():
        if z.GetNetname() == net and not z.GetIsRuleArea() and z.IsOnLayer(layer): s.BooleanAdd(z.GetFilledPolysList(layer))
    for t in b.GetTracks():
        if t.GetNetname() == net and t.IsOnLayer(layer): t.TransformShapeToPolygon(s, layer, 0, mm(0.005), pcbnew.ERROR_INSIDE)
    for p in pads[net]:
        if p.IsOnLayer(layer): p.TransformShapeToPolygon(s, layer, 0, mm(0.005), pcbnew.ERROR_INSIDE)
    s.Simplify(); return s
def connected(cu, terms, vterms, w):
    """cu: {layer: polyset}; terms: pad groups (on any of their layers); vterms: via clusters joining F and B. True if one piece."""
    par = {}
    def f(a):
        while par.setdefault(a, a) != a: a = par[a]
        return a
    def join(a, c): par[f(a)] = f(c)
    er = {}
    for L, sh in cu.items():
        k = 1.0 if L in (pcbnew.F_Cu, pcbnew.B_Cu) else 2.0                # inner copper is half as thick: it must be twice as wide
        e = pcbnew.SHAPE_POLY_SET(sh); e.Inflate(-mm(k * w / 2) + 1, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, mm(0.005)); e.Simplify(); er[L] = e
    def touch(L, pos, r): return [(L, i) for i in range(er[L].OutlineCount()) if er[L].COutline(i).Collide(pos, mm(w / 2) + r)]
    for g in vterms:                                             # a via cluster ties its pieces on both layers together
        hits = [h for L in er for v in g for h in touch(L, v.GetPosition(), mm(0.3))]
        for h in hits[1:]: join(h, hits[0])
    roots = []
    for g in terms:
        hits = [h for p in g for L in er if p.IsOnLayer(L) for h in touch(L, p.GetPosition(), max(p.GetSize().x, p.GetSize().y) // 2 + fine_r(p))]
        if not hits: return False
        for h in hits[1:]: join(h, hits[0])
        roots.append(hits[0])
    return len({f(r) for r in roots}) == 1
res = []
for net in sorted(pads):
    if ONLY and not ONLY.search(net): continue
    W, fam = need(net)
    groups = collections.defaultdict(list)
    for p in pads[net]: groups[p.GetParentFootprint().GetReference()].append(p)
    terms = list(groups.values()); vt = via_terms(net)
    if len(terms) < 2: continue
    inner = [L for L in (pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.In5_Cu) if any(z.GetNetname() == net and z.GetLayer() == L for z in b.Zones()) or any(t.GetNetname() == net and t.Type() != pcbnew.PCB_VIA_T and t.GetLayer() == L and (pcbnew.ToMM(t.GetWidth()) >= 1.0 or SMALL.match(net)) for t in b.GetTracks())]
    cu = {L: copper(net, L) for L in (pcbnew.F_Cu, pcbnew.B_Cu, *inner)}       # inner-layer copper areas of the net count too (at half weight)
    if not connected(cu, terms, vt, 0.1): res.append((fam, net, 0.0, W, False)); continue
    lo, hi = 0.1, 8.0
    while hi - lo > 0.02:
        mid = (lo + hi) / 2
        if connected(cu, terms, vt, mid): lo = mid
        else: hi = mid
    res.append((fam, net, round(lo, 2), W, connected(cu, terms, vt, W - 0.001)))   # pass = still one piece at the need itself
    # (no tolerance; the 0.001 mm only absorbs polygon rounding, so a track drawn exactly at the need passes; R1b)
def one_layer(net, L, w):
    """True if the net's copper on layer L alone, eroded by w/2, still joins all its terminals on that layer (pads, via clusters)."""
    e = pcbnew.SHAPE_POLY_SET(copper(net, L)); e.Inflate(-mm(w / 2) + 1, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, mm(0.005)); e.Simplify()
    terms = [[p.GetPosition()] for p in pads[net] if p.IsOnLayer(L)] + [[v.GetPosition() for v in g] for g in via_terms(net)]
    hit = []
    for g in terms:
        ids = {i for i in range(e.OutlineCount()) for q in g if e.COutline(i).Collide(q, mm(w / 2) + mm(0.6))}
        if not ids: return False
        hit.append(ids)
    return len(hit) >= 2 and any(all(i in h for h in hit) for i in set.union(*hit))
def layer_width(net, L):
    lo, hi = 0.0, 10.0
    while hi - lo > 0.05:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if one_layer(net, L, mid) else (lo, mid)
    return round(lo, 2)
par = {}                                     # nets below need on one layer but run on F and B in parallel, joined by >= 6 vias
for fam_, net, w, W, ok in res:
    if 0 < w and not ok and len(vias[net]) >= 6:
        f_, b_ = layer_width(net, pcbnew.F_Cu), layer_width(net, pcbnew.B_Cu)
        if f_ > 0 and b_ > 0 and f_ + b_ >= W: par[net] = (f_, b_)
for net, (f_, b_) in par.items(): print(f"  {net}: F {f_} + B {b_} = {f_ + b_:.2f} mm summed, F and B in parallel joined by {len(vias[net])} vias >= need")
for fam_, net, w, W, ok in res:                                 # heater outputs: per-layer widths always shown (R1b)
    if re.match(r"^HE\d_[PN]$", net):
        print(f"  {net}: summed {w} mm | F alone {layer_width(net, pcbnew.F_Cu)} | B alone {layer_width(net, pcbnew.B_Cu)} | need {W} | {'pass' if ok or net in par else 'BELOW NEED'}")
fam = collections.defaultdict(list)
for r in res: fam[r[0]].append(r)
for f, rs in fam.items():
    joined = [r for r in rs if r[2] > 0]; worst = min(joined, key=lambda r: r[2]) if joined else None
    bad = [f"{r[1]} {r[2]}" for r in rs if not r[4] and r[1] not in par]
    print(f"{f:28} nets {len(rs):3} | narrowest {worst[2] if worst else '-'} mm ({worst[1] if worst else ''}) need {rs[0][3]} | below need: {len(bad)} {bad[:8]}")
