"""Widen supply tracks to their class width (R1c). KiCad Python: sup_widen.py board.kicad_pcb [report]
Nets: the Power class of mainboard.kicad_pro whose class width is above 0.15 mm (track 0.4 mm). Area: the round-3 work area
x 236-338, y 0-121 (corner + J62 area); locked copper is never touched. A segment keeps its width when any point of it lies within
2 mm of a fine-pitch pad (centre spacing <= 0.45 mm inside its part) or between the pad rows of the CM5 sockets J57 / J58.
Otherwise it gets the largest of 0.4 / 0.3 / 0.25 / 0.2 mm that keeps the class clearance (0.15 mm; 0.2 mm to high-current and analog
copper) to every other-net pad, via and track on its layer, and 0.4 mm to the board edge. 'report' changes nothing and lists every
chain of same-width segments narrower than the class width and longer than 2 mm, with the reason.
shortcut: zone fills are not obstacles (they re-fill around the track); the rule check afterwards is the real test."""
import sys, re, math, json, collections, pcbnew
BRD = sys.argv[1]; REPORT = "report" in sys.argv[2:]; board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM
pro = json.load(open(BRD.rsplit(".", 1)[0] + ".kicad_pro"))["net_settings"]
cls_w = {c["name"]: c["track_width"] for c in pro["classes"]}
pats = [(re.compile("^" + re.escape(a["pattern"]).replace(r"\*", ".*").replace(r"\?", ".") + "$"), a["netclass"]) for a in pro["netclass_patterns"]]
def nclass(n): return next((c for rx, c in pats if rx.match(n)), "Default")
AREA = (236.0, 0.0, 338.5, 121.0); CELL = 2.0; STEPS = [1.0, 0.8, 0.6, 0.5, 0.4, 0.3, 0.25, 0.2]
CLUSTER = (177.4, 108.4, 214.6, 145.6)                            # processor cluster: never touched
PROT = [CLUSTER, (0, 153.0, 338.5, 220.5), (7.0, 7.0, 94.5, 50.83), (7.0, 111.0, 111.5, 149.9), (95.6, 0.17, 140.7, 46.5)]   # + driver row, VIN, VMOT, heaters
# current-carrying supplies (hc_check families, R2 pre-step): outer width = the hc_check need, inner layers twice that (thinner copper)
NEEDW = {"USBA1_VBUS": 0.5, "USBA2_VBUS": 0.5, "VBUS_C": 0.4, "+5V_IO": 0.3, "CM5_3V3": 0.25}
INNER = (pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.In4_Cu, pcbnew.In5_Cu, pcbnew.In6_Cu)
def target(net, lay): return max(cls_w["Power"], NEEDW.get(net, 0.0) * (2 if lay in INNER else 1))
HCA = lambda n: nclass(n) in ("HighCurrent", "Analog")
grid = collections.defaultdict(list)
def put(o, x0, y0, x1, y1):
    for cx in range(int((x0 - 1) // CELL), int((x1 + 1) // CELL) + 1):
        for cy in range(int((y0 - 1) // CELL), int((y1 + 1) // CELL) + 1): grid[(cx, cy)].append(o)
fine = []                                                    # fine-pitch pads: (x, y)
for f in board.GetFootprints():
    ps = [(MM(p.GetPosition().x), MM(p.GetPosition().y)) for p in f.Pads()]
    for i, a in enumerate(ps):
        if any(0 < math.dist(a, c) <= 0.45 for j, c in enumerate(ps) if j != i): fine.append(a)
rows = []
for r in ("J57", "J58"):
    f = board.FindFootprintByReference(r); ys = sorted({round(MM(p.GetPosition().y), 2) for p in f.Pads()}); xs = [MM(p.GetPosition().x) for p in f.Pads()]
    rows.append((min(xs) - 0.2, ys[0], max(xs) + 0.2, ys[-1]))
fgrid = collections.defaultdict(list)
for x, y in fine: fgrid[(int(x // CELL), int(y // CELL))].append((x, y))
def near_fine(x, y):
    if any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for r in rows): return "between the J57/J58 pin rows"
    for cx in range(int(x // CELL) - 2, int(x // CELL) + 3):
        for cy in range(int(y // CELL) - 2, int(y // CELL) + 3):
            if any(math.dist((x, y), q) < 2.0 for q in fgrid.get((cx, cy), ())): return "within 2 mm of a 0.4 mm-pitch pin"
    return None
def cand(t):
    if t.Type() == pcbnew.PCB_VIA_T or nclass(t.GetNetname()) != "Power" or MM(t.GetWidth()) >= target(t.GetNetname(), t.GetLayer()) - 1e-6: return False
    ps = (t.GetStart(), t.GetEnd())                               # locked copper counts too (R2 pre-step), except the cluster
    if any(CLUSTER[0] <= MM(p.x) <= CLUSTER[2] and CLUSTER[1] <= MM(p.y) <= CLUSTER[3] for p in ps): return False
    if t.GetNetname() in NEEDW:                                     # current-carrying: whole board except the protected areas
        return not any(r[0] <= MM(p.x) <= r[2] and r[1] <= MM(p.y) <= r[3] for p in ps for r in PROT)
    return any(AREA[0] <= MM(p.x) <= AREA[2] and AREA[1] <= MM(p.y) <= AREA[3] for p in ps)
n_split = 0                                                  # a segment that leaves the 2 mm zone is cut at the zone edge (and every 1 mm), so only the
if not REPORT:                                               # part near the fine-pitch pin keeps 0.15 mm (R1c)
    for t in [t for t in board.GetTracks() if cand(t)]:
        x0, y0, x1, y1 = MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y)
        k = max(1, int(math.hypot(x1 - x0, y1 - y0) / 0.05)); st = [bool(near_fine(x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k)) for i in range(k + 1)]
        cuts = sorted({i for i in range(1, k + 1) if st[i] != st[i - 1]} | {i for i in range(20, k - 9, 20)})   # and every 1 mm: a
        #   neck-down only where a neighbour is close, not over the whole segment
        if not cuts: continue
        pts = [0] + cuts + [k]; P = lambda i: pcbnew.VECTOR2I(mm(x0 + (x1 - x0) * i / k), mm(y0 + (y1 - y0) * i / k))
        t.SetEnd(P(pts[1]))
        for a, c in zip(pts[1:], pts[2:]):
            u = pcbnew.PCB_TRACK(board); u.SetStart(P(a)); u.SetEnd(P(c)); u.SetWidth(t.GetWidth()); u.SetLayer(t.GetLayer()); u.SetNet(t.GetNet()); board.Add(u)
        n_split += 1
for p in board.GetPads():
    bb = p.GetBoundingBox(); r = [MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom())]
    lay = None if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD else (pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu)
    put([p.GetNetname(), lay, "r", r], *r)
segs = []
for t in board.GetTracks():
    n = t.GetNetname()
    if t.Type() == pcbnew.PCB_VIA_T:
        x, y, d = MM(t.GetPosition().x), MM(t.GetPosition().y), MM(t.GetWidth(pcbnew.F_Cu)); put([n, None, "c", [x, y, d / 2]], x - d / 2, y - d / 2, x + d / 2, y + d / 2); continue
    x0, y0, x1, y1, w = MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y), MM(t.GetWidth())
    o = [n, t.GetLayer(), "s", [x0, y0, x1, y1, w / 2]]; put(o, min(x0, x1) - w, min(y0, y1) - w, max(x0, x1) + w, max(y0, y1) + w)
    if cand(t): segs.append((t, o))
def dist(o, x, y):
    k, d = o[2], o[3]
    if k == "c": return math.hypot(x - d[0], y - d[1]) - d[2]
    if k == "r": return math.hypot(max(d[0] - x, 0, x - d[2]), max(d[1] - y, 0, y - d[3]))
    ax, ay, bx, by, hw = d; vx, vy = bx - ax, by - ay; L = vx * vx + vy * vy
    u = 0 if L == 0 else max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / L))
    return math.hypot(x - ax - u * vx, y - ay - u * vy) - hw
ZONES = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() != "GND" and z.GetLayer() not in (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu)]
bb = board.GetBoardEdgesBoundingBox(); E = (MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom()))
why = {}; n_w = 0
for t, o in segs:
    net, lay = o[0], o[1]; x0, y0, x1, y1, hw = o[3]; L = math.hypot(x1 - x0, y1 - y0); k = max(1, int(L / 0.05)); free = 9.0; block = None
    reason = None
    for i in range(k + 1):
        x, y = x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k
        reason = reason or near_fine(x, y)
        free = min(free, x - E[0] - 0.4, y - E[1] - 0.4, E[2] - x - 0.4, E[3] - y - 0.4)
        for cx in (int((x - 1) // CELL), int((x + 1) // CELL)):
            for cy in (int((y - 1) // CELL), int((y + 1) // CELL)):
                for q in grid.get((cx, cy), ()):
                    if q[0] != net and (q[1] is None or q[1] == lay):
                        f = dist(q, x, y) - (0.2 if HCA(q[0]) else 0.15)
                        if f < free: free = f; block = (q[0], round(x, 2), round(y, 2))
    if reason: why[t.m_Uuid.AsString()] = reason; continue
    tg = target(net, lay)
    zs = [z for z in ZONES if z.GetLayer() == lay and z.GetNetname() != net]
    def zone_ok(c):                                                # a wider track must not cut into another net's copper area (high-current areas)
        for i in range(k + 1):
            v = pcbnew.VECTOR2I(mm(x0 + (x1 - x0) * i / k), mm(y0 + (y1 - y0) * i / k))
            if any(z.Outline().Collide(v, mm(c / 2 + 0.2)) for z in zs): return False
        return True
    nw = next((c for c in [tg] + [c for c in STEPS if c < tg] if c / 2 <= free + 1e-9 and (c <= 2 * hw + 1e-6 or zone_ok(c))), None)
    if not REPORT and nw and nw > 2 * hw + 1e-6:
        t.SetWidth(mm(nw)); o[3][4] = nw / 2; n_w += 1
    if (nw or 0) < tg - 1e-6: why[t.m_Uuid.AsString()] = f"clearance to {block[0]} at {block[1]}, {block[2]}" if block else "board edge"
if not REPORT:
    pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board); print("segments split (2 mm zone edge, 1 mm pieces):", n_split, "| segments widened:", n_w, "of", len(segs))
# chains (reviewer's definition): consecutive segments of one net and layer, each narrower than its target, together over 2 mm
narrow = [t for t, o in segs if MM(t.GetWidth()) < target(t.GetNetname(), t.GetLayer()) - 1e-6]
key = lambda p: (round(MM(p.x), 3), round(MM(p.y), 3))
par = {id(t): id(t) for t in narrow}; byid = {id(t): t for t in narrow}
def f(a):
    while par[a] != a: a = par[a]
    return a
ends = collections.defaultdict(list)
for t in narrow:
    for p in (t.GetStart(), t.GetEnd()): ends[(t.GetNetname(), t.GetLayer(), key(p))].append(id(t))
for v in ends.values():
    for a in v[1:]: par[f(a)] = f(v[0])
ch = collections.defaultdict(list)
for t in narrow: ch[f(id(t))].append(t)
out = []
for g in ch.values():
    L = sum(MM(t.GetLength()) for t in g)
    if L <= 2.0: continue
    rs = collections.Counter(why.get(t.m_Uuid.AsString(), "?") for t in g); t0 = g[0]
    out.append((t0.GetNetname(), board.GetLayerName(t0.GetLayer()), min(round(MM(t.GetWidth()), 2) for t in g), round(L, 1), round(MM(t0.GetStart().x), 2), round(MM(t0.GetStart().y), 2), rs.most_common(2)))
out.sort(key=lambda r: (r[0], -r[3]))
for r in out: print(f"  {r[0]:10} {r[1]:6} min {r[2]} mm  length {r[3]} mm  at {r[4]}, {r[5]}  reason: {r[6]}")
print("narrow supply sections longer than 2 mm in the work area:", len(out), "| nets:", dict(collections.Counter(r[0] for r in out)))
