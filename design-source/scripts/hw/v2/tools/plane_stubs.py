"""Connect open power-plane pads with a short stub and a via (the autorouter leaves many of these).
Run with KiCad's Python: plane_stubs.py board.kicad_pcb drc.json   (edits the board in place, refills zones)
Only pads listed as unconnected in the DRC report, on nets that have a plane or pour, are touched. Every new via and stub is
checked against all other-net copper (0.16 mm), holes and the board edge before it is added."""
import sys, json, math, re, collections, pcbnew
BRD, DRC = sys.argv[1], sys.argv[2]
board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM
PLANE = {"GND": (0.5, 0.3), "+3V3": (0.5, 0.3), "VMOT": (0.6, 0.3), "+24V": (0.6, 0.3)}     # net -> via diameter, drill
CLR = 0.2; CELL = 2.0      # v2: 0.2 mm (high-current class clearance); the board rule is 0.15
grid = collections.defaultdict(list)                     # (cx, cy) -> obstacles: (net, layers or None=all, kind, data)
def put(o, x0, y0, x1, y1):
    for cx in range(int((x0 - 1) // CELL), int((x1 + 1) // CELL) + 1):
        for cy in range(int((y0 - 1) // CELL), int((y1 + 1) // CELL) + 1): grid[(cx, cy)].append(o)
def add_pad(p):
    b = p.GetBoundingBox(); r = (MM(b.GetLeft()), MM(b.GetTop()), MM(b.GetRight()), MM(b.GetBottom()))
    th = p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD
    lay = None if th else (pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu)
    put((p.GetNetname(), lay, "r", r), *r)
def add_via(net, x, y, d): put((net, None, "c", (x, y, d / 2)), x - d / 2, y - d / 2, x + d / 2, y + d / 2)
def add_seg(net, lay, x0, y0, x1, y1, w): put((net, lay, "s", (x0, y0, x1, y1, w / 2)), min(x0, x1) - w, min(y0, y1) - w, max(x0, x1) + w, max(y0, y1) + w)
for p in board.GetPads(): add_pad(p)
for t in board.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T:
        add_via(t.GetNetname(), MM(t.GetPosition().x), MM(t.GetPosition().y), MM(t.GetBoundingBox().GetWidth()))
    else: add_seg(t.GetNetname(), t.GetLayer(), MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y), MM(t.GetWidth()))
def dist(o, x, y):
    k, d = o[2], o[3]
    if k == "c": return math.hypot(x - d[0], y - d[1]) - d[2]
    if k == "r": return math.hypot(max(d[0] - x, 0, x - d[2]), max(d[1] - y, 0, y - d[3]))
    ax, ay, bx, by, hw = d; vx, vy = bx - ax, by - ay; L = vx * vx + vy * vy
    u = 0 if L == 0 else max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / L))
    return math.hypot(x - ax - u * vx, y - ay - u * vy) - hw
def clear(x, y, r, net, lay, same_gap=None):
    """True if a disc of radius r at (x, y) clears other-net copper on layer lay (None = all layers) by CLR."""
    for o in grid[(int(x // CELL), int(y // CELL))]:
        if lay is not None and o[1] is not None and o[1] != lay: continue
        if o[0] == net:
            if same_gap is not None and o[2] == "c" and dist(o, x, y) < r + same_gap: return False    # keep drilled holes apart
            continue
        if dist(o, x, y) < r + CLR: return False
    return True
bb = board.GetBoardEdgesBoundingBox(); EX0, EY0, EX1, EY1 = MM(bb.GetLeft()) + 1, MM(bb.GetTop()) + 1, MM(bb.GetRight()) - 1, MM(bb.GetBottom()) - 1
zones = collections.defaultdict(list)
for z in board.Zones():
    if z.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu): zones[z.GetNetname()].append(z)       # inner planes and pours a via can land on
nopour = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowZoneFills()]
def in_plane(net, x, y):
    pt = pcbnew.VECTOR2I(mm(x), mm(y))
    if any(z.Outline().Collide(pt, mm(0.6)) for z in nopour): return False      # Kelvin areas: planes do not fill there
    return any(z.Outline().Contains(pt) and all(not z.Outline().Collide(pt, mm(0.8)) or z.Outline().Contains(pcbnew.VECTOR2I(mm(x + dx), mm(y + dy)))
               for dx, dy in ((0.8, 0), (-0.8, 0), (0, 0.8), (0, -0.8))) for z in zones[net])
pads = {}
for p in board.GetPads():
    if p.GetNetname() in PLANE and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD: pads.setdefault(p.GetNetname(), []).append(p)
todo = {}
for u in json.load(open(DRC)).get("unconnected_items", []):
    for it in u["items"]:
        m = re.search(r"\[([^\]]+)\]", it["description"])
        if not m or m.group(1) not in PLANE or "ad" not in it["description"].split("[")[0]: continue     # "Pad" / "PTH pad" items only
        net = m.group(1); x, y = it["pos"]["x"], it["pos"]["y"]
        best = min(pads.get(net, []), key=lambda p: math.hypot(MM(p.GetPosition().x) - x, MM(p.GetPosition().y) - y), default=None)
        if best is not None and math.hypot(MM(best.GetPosition().x) - x, MM(best.GetPosition().y) - y) < 3: todo[(net, best.GetPosition().x, best.GetPosition().y)] = best
done = fail = 0
for (net, _, _), p in todo.items():
    vd, drill = PLANE[net]; rv = vd / 2; lay = pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
    px, py = MM(p.GetPosition().x), MM(p.GetPosition().y); b = p.GetBoundingBox()
    own = (MM(b.GetLeft()), MM(b.GetTop()), MM(b.GetRight()), MM(b.GetBottom()))
    w = max(0.15, min(0.3, own[2] - own[0] - 0.05, own[3] - own[1] - 0.05)); ok = None
    for r in [0.5 + 0.15 * i for i in range(44)]:
        for a in range(48):
            x, y = px + r * math.cos(a * math.pi / 24), py + r * math.sin(a * math.pi / 24)
            if not (EX0 < x < EX1 and EY0 < y < EY1): continue
            if math.hypot(max(own[0] - x, 0, x - own[2]), max(own[1] - y, 0, y - own[3])) < rv + 0.1: continue      # via stays off its own pad
            if not clear(x, y, rv, net, None, same_gap=0.25) or not in_plane(net, x, y): continue
            n = max(2, int(r / 0.05))
            if all(clear(px + (x - px) * i / n, py + (y - py) * i / n, w / 2, net, lay) for i in range(n + 1)): ok = (x, y); break
        if ok: break
    if not ok: fail += 1; continue
    x, y = ok; ni = board.FindNet(net)
    v = pcbnew.PCB_VIA(board); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y))); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    try: v.SetWidth(pcbnew.F_Cu, mm(vd))
    except TypeError: v.SetWidth(mm(vd))
    v.SetDrill(mm(drill)); v.SetNet(ni); v.SetLocked(True); board.Add(v)
    t = pcbnew.PCB_TRACK(board); t.SetStart(p.GetPosition()); t.SetEnd(pcbnew.VECTOR2I(mm(x), mm(y))); t.SetWidth(mm(w)); t.SetLayer(lay); t.SetNet(ni); t.SetLocked(True); board.Add(t)
    add_via(net, x, y, vd); add_seg(net, lay, px, py, x, y, w); done += 1
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
print(f"plane pads listed open: {len(todo)} | stub + via added: {done} | no clear spot found: {fail}")
