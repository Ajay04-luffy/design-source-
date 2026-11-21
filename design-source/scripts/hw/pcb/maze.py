"""Local maze router for the connections the autorouter left open. Run with KiCad's Python:
    maze.py board.kicad_pcb drc.json [swap]      (edits the board in place, refills zones, writes <board>.maze.json)
For every unconnected item in the DRC report it searches a 0.1 mm grid (A*) on the five signal layers inside a window around the two
ends. Nets with a power plane may instead end in a via anywhere on their plane. 'swap' starts from the other end of each item.
Skipped on purpose: high-current nets (they need copper areas, not thin tracks) and ends more than MAXLEN apart.
shortcut: no rip-up; clearance is checked on a grid with a safety margin, the real check is the DRC run afterwards (see unmaze.py)."""
import sys, json, math, re, heapq, collections, pcbnew
BRD, DRC = sys.argv[1], sys.argv[2]; SWAP = "swap" in sys.argv[3:]; RIP = "rip" in sys.argv[3:]; RIPCOST = 10; MAXVICT = 3; dead = set()
board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM
LNAME = ["F.Cu", "In2.Cu", "In3.Cu", "In5.Cu", "B.Cu"]; LID = [board.GetLayerID(n) for n in LNAME]; LI = {l: i for i, l in enumerate(LID)}; NL = 5
PLANE = {"GND", "+3V3", "VMOT", "+24V"}
SKIP = re.compile(r"^(VIN|VMOT)_(F|P|S|RAW)$|^M\d+_O[AB][12]$|^M\d+_RS[AB]$")
TIGHT = "tight" in sys.argv[3:]      # last-mile mode: 0.127 mm stubs at 0.10 mm clearance (own DRC rule), 0.45/0.25 vias
G = 0.1; CLR = 0.10 if TIGHT else 0.15; MARGIN = 0.02; VD, VDRILL = (0.45, 0.25) if TIGHT else (0.5, 0.3); MAXLEN = 160.0; PAD = 5.0; VIACOST = 14; CELL = 2.0
def width(net): return 0.127 if TIGHT else 0.4 if net in ("VMOT", "+24V") else 0.25 if net in ("+3V3", "GND", "VDDA") else 0.15
ANALOG = re.compile(r"^TH\d|^TC\d_[PN]$|_SENSE$|^IMON_|^HS\w_IMON$")

grid = collections.defaultdict(list)          # obstacle = (net, layer index or None = all, kind, data, tag)   tag: 'v' via, 'p' smd pad, 't' other
def put(o, x0, y0, x1, y1):
    for cx in range(int((x0 - 1) // CELL), int((x1 + 1) // CELL) + 1):
        for cy in range(int((y0 - 1) // CELL), int((y1 + 1) // CELL) + 1): grid[(cx, cy)].append(o)
def add_via(net, x, y, d): put((net, None, "c", (x, y, d / 2), "v"), x - d / 2, y - d / 2, x + d / 2, y + d / 2)
def add_seg(net, li, x0, y0, x1, y1, w, obj=None): put((net, li, "s", (x0, y0, x1, y1, w / 2), "t", obj), min(x0, x1) - w, min(y0, y1) - w, max(x0, x1) + w, max(y0, y1) + w)
for p in board.GetPads():
    b = p.GetBoundingBox(); r = (MM(b.GetLeft()), MM(b.GetTop()), MM(b.GetRight()), MM(b.GetBottom()))
    smd = p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
    put((p.GetNetname(), (0 if p.IsOnLayer(pcbnew.F_Cu) else 4) if smd else None, "r", r, "p" if smd else "v"), *r)
for t in board.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T: add_via(t.GetNetname(), MM(t.GetPosition().x), MM(t.GetPosition().y), MM(t.GetBoundingBox().GetWidth()))
    elif t.GetLayer() in LI: add_seg(t.GetNetname(), LI[t.GetLayer()], MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y), MM(t.GetWidth()), t)
def dist(o, x, y):
    k, d = o[2], o[3]
    if k == "c": return math.hypot(x - d[0], y - d[1]) - d[2]
    if k == "r": return math.hypot(max(d[0] - x, 0, x - d[2]), max(d[1] - y, 0, y - d[3]))
    ax, ay, bx, by, hw = d; vx, vy = bx - ax, by - ay; L = vx * vx + vy * vy
    u = 0 if L == 0 else max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / L))
    return math.hypot(x - ax - u * vx, y - ay - u * vy) - hw
bb = board.GetBoardEdgesBoundingBox(); EX0, EY0, EX1, EY1 = MM(bb.GetLeft()) + 0.6, MM(bb.GetTop()) + 0.6, MM(bb.GetRight()) - 0.6, MM(bb.GetBottom()) - 0.6
planes = collections.defaultdict(list)
for z in board.Zones():
    if z.GetLayer() not in LI and "pour" not in z.GetZoneName(): planes[z.GetNetname()].append(z)      # real planes only (In1, In4, In6)
def in_plane(net, x, y):
    return any(all(z.Outline().Contains(pcbnew.VECTOR2I(mm(x + dx), mm(y + dy))) for dx, dy in ((0, 0), (0.8, 0), (-0.8, 0), (0, 0.8), (0, -0.8))) for z in planes[net])

def parse(it):
    d = it["description"]; m = re.search(r"\[([^\]]*)\]", d); kind = d.split("[")[0].strip().split()[0]
    if kind == "Zone": return None
    ls = [LNAME.index(n) for n in re.findall(r"(\S+\.Cu)", d) if n in LNAME]
    if kind in ("Via", "PTH") or not ls: ls = list(range(NL))
    return (m.group(1), it["pos"]["x"], it["pos"]["y"], ls, kind)

def route(net, a, b, plane, w, rip=False):
    """a, b = (x, y, layers) or b None (plane only). Returns list of ('s', layer, x0, y0, x1, y1) / ('v', x, y) or None."""
    clr = 0.2 if ANALOG.search(net) else CLR; it = w / 2 + clr + MARGIN; iv = VD / 2 + max(clr, 0.15) + MARGIN
    xs = [a[0]] + ([b[0]] if b else []); ys = [a[1]] + ([b[1]] if b else [])
    X0, Y0 = max(EX0, min(xs) - PAD), max(EY0, min(ys) - PAD)
    X0 += (a[0] - X0) % G; Y0 += (a[1] - Y0) % G          # grid passes exactly through the start point (fine-pitch pads leave no slack)
    X1, Y1 = min(EX1, max(xs) + PAD), min(EY1, max(ys) + PAD)
    W, H = int((X1 - X0) / G) + 1, int((Y1 - Y0) / G) + 1
    if W < 3 or H < 3: return None
    blocked = [bytearray(W * H) for _ in range(NL)]; viab = bytearray(W * H); seen = set()
    soft = [bytearray(W * H) for _ in range(NL)] if rip else blocked      # other-net tracks: removable in rip mode
    for cx in range(int(X0 // CELL), int(X1 // CELL) + 1):
        for cy in range(int(Y0 // CELL), int(Y1 // CELL) + 1):
            for o in grid.get((cx, cy), ()):
                if id(o) in seen or id(o) in dead: continue
                seen.add(id(o)); same = o[0] == net
                if same and o[4] == "t": continue
                rt = 0 if same else it; rv = (VD / 2 + 0.3 if o[4] == "v" else VD / 2 + 0.1) if same else iv; rmax = max(rt, rv)
                k, d = o[2], o[3]
                if k == "c": bx0, by0, bx1, by1 = d[0] - d[2], d[1] - d[2], d[0] + d[2], d[1] + d[2]
                elif k == "r": bx0, by0, bx1, by1 = d
                else: bx0, by0, bx1, by1 = min(d[0], d[2]) - d[4], min(d[1], d[3]) - d[4], max(d[0], d[2]) + d[4], max(d[1], d[3]) + d[4]
                i0, i1 = max(0, int((bx0 - rmax - X0) / G)), min(W - 1, int((bx1 + rmax - X0) / G) + 1)
                j0, j1 = max(0, int((by0 - rmax - Y0) / G)), min(H - 1, int((by1 + rmax - Y0) / G) + 1)
                lays = range(NL) if o[1] is None else (o[1],); tgt = soft if (o[4] == "t" and o[1] is not None and not SKIP.search(o[0]) and o[0] not in PLANE) else blocked
                for j in range(j0, j1 + 1):
                    y = Y0 + j * G; row = j * W
                    for i in range(i0, i1 + 1):
                        dd = dist(o, X0 + i * G, y)
                        if dd < rv: viab[row + i] = 1
                        if dd < rt:
                            for l in lays: tgt[l][row + i] = 1
    cell = lambda x, y: (min(W - 1, max(0, round((x - X0) / G))), min(H - 1, max(0, round((y - Y0) / G))))
    ai, aj = cell(a[0], a[1]); goals = set()
    if b:
        bi, bj = cell(b[0], b[1]); goals = {(l * H + bj) * W + bi for l in b[2]}
    h = (lambda i, j: math.hypot(i - bi, j - bj)) if (b and not plane) else (lambda i, j: 0)
    pq = []; best = {}; prev = {}
    for l in a[2]:
        s = (l * H + aj) * W + ai; best[s] = 0; heapq.heappush(pq, (h(ai, aj), 0, s))
    pcache = {}; end = None; pops = 0
    while pq:
        f, g, s = heapq.heappop(pq)
        if g > best.get(s, 1e9): continue
        pops += 1
        if pops > 5000000: break
        l, rem = divmod(s, W * H); j, i = divmod(rem, W)
        if s in goals: end = (s, False); break
        if plane and not viab[rem] and (i - ai) ** 2 + (j - aj) ** 2 >= 64:
            if rem not in pcache: pcache[rem] = in_plane(net, X0 + i * G, Y0 + j * G)
            if pcache[rem]: end = (s, True); break
        bl = blocked[l]
        for di, dj, c in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.42), (1, -1, 1.42), (-1, 1, 1.42), (-1, -1, 1.42)):
            ni, nj = i + di, j + dj
            if not (0 <= ni < W and 0 <= nj < H): continue
            n = nj * W + ni; ns = l * W * H + n
            if bl[n] and ns not in goals: continue
            if di and dj and (bl[j * W + ni] or bl[nj * W + i]): continue
            ng = g + c + (RIPCOST if rip and soft[l][n] else 0)
            if ng < best.get(ns, 1e9): best[ns] = ng; prev[ns] = s; heapq.heappush(pq, (ng + h(ni, nj), ng, ns))
        if not viab[rem]:
            for l2 in range(NL):
                ns = l2 * W * H + rem
                if l2 != l and ((not blocked[l2][rem] and not soft[l2][rem]) or ns in goals) and g + VIACOST < best.get(ns, 1e9):
                    best[ns] = g + VIACOST; prev[ns] = s; heapq.heappush(pq, (g + VIACOST + h(i, j), g + VIACOST, ns))
    POPS.append(pops)
    if not end: return None
    path = [end[0]]
    while path[-1] in prev: path.append(prev[path[-1]])
    path.reverse(); out = []; pts = []
    def xy(s): rem = s % (W * H); return (X0 + (rem % W) * G, Y0 + (rem // W) * G)
    def flush(l):
        if len(pts) > 1:
            keep = [pts[0]]
            for k in range(1, len(pts) - 1):
                (x0, y0), (x1, y1), (x2, y2) = keep[-1], pts[k], pts[k + 1]
                if abs((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) > 1e-9: keep.append(pts[k])
            keep.append(pts[-1])
            for p, q in zip(keep, keep[1:]): out.append(("s", l, p[0], p[1], q[0], q[1]))
    l0 = path[0] // (W * H); pts = [(a[0], a[1]), xy(path[0])]
    for s in path[1:]:
        l = s // (W * H)
        if l != l0: flush(l0); out.append(("v",) + xy(s)); pts = [xy(s)]; l0 = l
        else: pts.append(xy(s))
    if end[1]: flush(l0); out.append(("v",) + xy(path[-1]))
    else: pts.append((b[0], b[1])); flush(l0)
    return out

jobs = []; POPS = []; RIPPED = []
for u in json.load(open(DRC)).get("unconnected_items", []):
    A, B = parse(u["items"][0]), parse(u["items"][1])
    if SWAP: A, B = B, A
    if A is None: A, B = B, A
    if A is None or SKIP.search(A[0]): continue
    net = A[0]; plane = net in PLANE
    padA, padB = A[4] == "Pad", B is not None and B[4] == "Pad"
    if plane and padB and not padA: A, B = B, A; padA = True       # a lone chip pin is the isolated end: start there
    far = B is not None and math.hypot(A[1] - B[1], A[2] - B[2]) > MAXLEN
    if far and not plane: continue
    if far: B = None      # far plane partner: go for the plane instead; near partner: join the two directly (always removes one open)
    if B is None and not plane: continue
    jobs.append((math.hypot(A[1] - B[1], A[2] - B[2]) if B else 0, net, A[1:], B[1:] if B else None, plane and (B is None or padA)))      # a pin may end at its partner or in a via on its plane
jobs.sort(key=lambda j: j[0]); ok = 0; log = []
for _, net, a, b, plane in jobs:
    r = None; POPS.clear(); vict = []
    for w in sorted({width(net)} if TIGHT else {width(net), 0.2, 0.15}, reverse=True):
        if w > width(net): continue
        r = route(net, a, b, plane, w) or (b and route(net, b, a, False, w))      # from the far end only the near end counts as arrival
        if r: break
    if not r and RIP:
        w = min(width(net), 0.2); r = route(net, a, b, plane, w, True) or (b and route(net, b, a, False, w, True))
        if r:
            clr = 0.2 if ANALOG.search(net) else CLR; vs = {}
            for e in r:
                pts = [(e[1], e[2])] if e[0] == "v" else [(e[2] + (e[4] - e[2]) * k / 40, e[3] + (e[5] - e[3]) * k / 40) for k in range(41)]
                rad = (VD / 2 if e[0] == "v" else w / 2) + clr + 0.01
                for x, y in pts:
                    for o in grid.get((int(x // CELL), int(y // CELL)), ()):
                        if o[4] == "t" and o[0] != net and id(o) not in dead and (e[0] == "v" or o[1] == e[1]) and dist(o, x, y) < rad: vs[id(o)] = o
            if len(vs) > MAXVICT or any(o[5] is None or o[0] in PLANE or SKIP.search(o[0]) for o in vs.values()): r = None
            else: vict = list(vs.values())
    for o in vict: board.Remove(o[5]); dead.add(id(o)); RIPPED.append(o[0])
    if not r: log.append({"net": net, "at": a[:2], "ok": False, "pops": POPS[-4:], "len": round(_)}); continue
    ni = board.FindNet(net); ok += 1
    for e in r:
        if e[0] == "v":
            v = pcbnew.PCB_VIA(board); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetPosition(pcbnew.VECTOR2I(mm(e[1]), mm(e[2]))); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
            try: v.SetWidth(pcbnew.F_Cu, mm(VD))
            except TypeError: v.SetWidth(mm(VD))
            v.SetDrill(mm(VDRILL)); v.SetNet(ni); board.Add(v); add_via(net, e[1], e[2], VD)
        else:
            t = pcbnew.PCB_TRACK(board); t.SetStart(pcbnew.VECTOR2I(mm(e[2]), mm(e[3]))); t.SetEnd(pcbnew.VECTOR2I(mm(e[4]), mm(e[5])))
            t.SetWidth(mm(w)); t.SetLayer(LID[e[1]]); t.SetNet(ni); board.Add(t); add_seg(net, e[1], e[2], e[3], e[4], e[5], w, t)
    log.append({"net": net, "at": a[:2], "ok": True, "items": r})
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
json.dump(log, open(BRD + ".maze.json", "w"))
print(f"jobs: {len(jobs)} | routed: {ok} | ripped: {RIPPED} | failed: {len(jobs) - ok}")
