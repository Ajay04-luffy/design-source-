"""Scripted fan-out: stub + via for SMD pads that have no copper yet (generalised rev-A plane_stubs.py). Run with KiCad's Python:
    fanout.py board.kicad_pcb refs U40,J57,...     every pad of these parts (signal pins get a via anywhere clear, preferring the
                                                   direction away from the part; supply/ground pins a via on their own plane)
    fanout.py board.kicad_pcb planes [refs] [inward]   every SMD pad on GND/+3V3/+24V/VMOT not yet joined to its plane (only of
                                                   these parts if refs given); inward: prefer the via toward the part centre (under
                                                   an FPC connector's body, so the pins' front stays free for the pairs, LESSONS 57)
Edits the board in place, refills zones. Clearance 0.2 mm to high-current nets and to their copper areas (outlines are kept clear,
so no high-current area is narrowed), 0.16 mm otherwise. New items are locked. Prints what could not be placed."""
import sys, math, re, collections, pcbnew
BRD, MODE = sys.argv[1], sys.argv[2]; REFS = set(sys.argv[3].split(",")) if len(sys.argv) > 3 and sys.argv[3] not in ("nopairs", "inward") else set()
INWARD = "inward" in sys.argv[3:]
NOPAIRS = "nopairs" in sys.argv[4:]
PAIRS = re.compile(r"^(CAM_D\d|DSI_D\d|DSI_C|HDMI_D\d|HDMI_CK|CAM_C)[PN]$|^(CM5_OTG|CM5_USB|HUB1|USBA\d|USBC|USBX|USB_MCU)_D[PM]$")
board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM
PLANE = {"GND": (0.5, 0.3), "+3V3": (0.5, 0.3), "VMOT": (0.6, 0.3), "+24V": (0.6, 0.3)}
HC = re.compile(r"^(VMOT|\+24V)|^VIN_|^M\d+_O[AB][12]$|^M\d+_RS[AB]$|^BRK_|^HE\d_|^B\w+_SW$|^\+12V_FAN$|^FAN\d_N$")
clr_of = lambda n: 0.2 if HC.search(n) else 0.16
CELL = 2.0; grid = collections.defaultdict(list)
def put(o, x0, y0, x1, y1):
    for cx in range(int((x0 - 1) // CELL), int((x1 + 1) // CELL) + 1):
        for cy in range(int((y0 - 1) // CELL), int((y1 + 1) // CELL) + 1): grid[(cx, cy)].append(o)
for p in board.GetPads():
    b = p.GetBoundingBox(); r = (MM(b.GetLeft()), MM(b.GetTop()), MM(b.GetRight()), MM(b.GetBottom()))
    lay = None if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD else (pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu)
    put((p.GetNetname(), lay, "r", r), *r)
def add_via(net, x, y, d): put((net, None, "c", (x, y, d / 2)), x - d / 2, y - d / 2, x + d / 2, y + d / 2)
def add_seg(net, lay, x0, y0, x1, y1, w): put((net, lay, "s", (x0, y0, x1, y1, w / 2)), min(x0, x1) - w, min(y0, y1) - w, max(x0, x1) + w, max(y0, y1) + w)
touched = collections.defaultdict(list)                        # net -> track/via end points (to see which pads already have copper)
for t in board.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T: x, y = MM(t.GetPosition().x), MM(t.GetPosition().y); add_via(t.GetNetname(), x, y, MM(t.GetWidth(pcbnew.F_Cu))); touched[t.GetNetname()].append((x, y))
    else:
        add_seg(t.GetNetname(), t.GetLayer(), MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y), MM(t.GetWidth()))
        touched[t.GetNetname()] += [(MM(t.GetStart().x), MM(t.GetStart().y)), (MM(t.GetEnd().x), MM(t.GetEnd().y))]
outer = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)]
def dist(o, x, y):
    k, d = o[2], o[3]
    if k == "c": return math.hypot(x - d[0], y - d[1]) - d[2]
    if k == "r": return math.hypot(max(d[0] - x, 0, x - d[2]), max(d[1] - y, 0, y - d[3]))
    ax, ay, bx, by, hw = d; vx, vy = bx - ax, by - ay; L = vx * vx + vy * vy
    u = 0 if L == 0 else max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / L))
    return math.hypot(x - ax - u * vx, y - ay - u * vy) - hw
def clear(x, y, r, net, lay, same_gap=None):
    c0 = clr_of(net)
    for o in grid[(int(x // CELL), int(y // CELL))]:
        if lay is not None and o[1] is not None and o[1] != lay: continue
        if o[0] == net:
            if same_gap is not None and o[2] == "c" and dist(o, x, y) < r + same_gap: return False
            if same_gap is not None and o[2] == "r" and o[1] is not None and dist(o, x, y) < r + 0.1: return False   # never a via in an SMD pad
            continue
        if dist(o, x, y) < r + max(c0, clr_of(o[0])): return False
    pt = pcbnew.VECTOR2I(mm(x), mm(y))
    for z in outer:
        if z.GetNetname() != net and (lay is None or z.GetLayer() == lay) and z.Outline().Collide(pt, mm(r + max(c0, clr_of(z.GetNetname())))): return False
    return True
bb = board.GetBoardEdgesBoundingBox(); EX0, EY0, EX1, EY1 = MM(bb.GetLeft()) + 1, MM(bb.GetTop()) + 1, MM(bb.GetRight()) - 1, MM(bb.GetBottom()) - 1
planes = collections.defaultdict(list)
for z in board.Zones():
    if not z.GetIsRuleArea() and z.GetLayer() in (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu): planes[z.GetNetname()].append(z)
nopour = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowZoneFills()]
def in_plane(net, x, y):
    pt = pcbnew.VECTOR2I(mm(x), mm(y))
    if any(z.Outline().Collide(pt, mm(0.6)) for z in nopour): return False
    hi = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetLayer() == pcbnew.In4_Cu and z.GetNetname() != net and z.Outline().Collide(pt, mm(0.8))]
    if net in ("+3V3", "+24V", "VMOT") and any(z.GetAssignedPriority() >= max([0] + [q.GetAssignedPriority() for q in planes[net] if q.Outline().Contains(pt)]) for z in hi): return False
    return any(z.Outline().Contains(pt) and all(z.Outline().Contains(pcbnew.VECTOR2I(mm(x + dx), mm(y + dy)))
               for dx, dy in ((0.8, 0), (-0.8, 0), (0, 0.8), (0, -0.8))) for z in planes[net])
board.BuildConnectivity(); conn = board.GetConnectivity()
def on_plane(p):
    return any(i.Type() == pcbnew.PCB_ZONE_T and i.GetLayer() in (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu) for i in conn.GetConnectedItems(p))
def has_copper(p):
    b = p.GetBoundingBox(); return any(b.Contains(pcbnew.VECTOR2I(mm(x), mm(y))) for x, y in touched[p.GetNetname()])
todo = []
for p in board.GetPads():
    n = p.GetNetname()
    if not n or p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD: continue
    fp = p.GetParentFootprint()
    in_area = any(z.GetNetname() == n and z.IsOnLayer(p.GetLayer() if p.IsOnLayer(pcbnew.F_Cu) is False else pcbnew.F_Cu) and z.Outline().Contains(p.GetPosition()) for z in outer)
    if NOPAIRS and PAIRS.search(n): continue                      # fast pairs leave as a pair on their own layer (pair router), no via per pin
    if MODE == "refs" and fp.GetReference() in REFS and not has_copper(p) and not in_area and (n not in PLANE or not on_plane(p)): todo.append(p)
    if MODE == "planes" and n in PLANE and not on_plane(p) and (not REFS or fp.GetReference() in REFS): todo.append(p)
todo.sort(key=lambda p: p.GetNetname() not in PLANE)                  # supply and ground pins choose their via spot first
done = fail = 0; failed = []
for p in todo:
    net = p.GetNetname(); vd, drill = PLANE.get(net, (0.5, 0.3)); rv = vd / 2; lay = pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
    px, py = MM(p.GetPosition().x), MM(p.GetPosition().y); b = p.GetBoundingBox()
    own = (MM(b.GetLeft()), MM(b.GetTop()), MM(b.GetRight()), MM(b.GetBottom()))
    w = max(0.12, min(0.3, own[2] - own[0] - 0.05, own[3] - own[1] - 0.05))
    fx, fy = MM(p.GetParentFootprint().GetPosition().x), MM(p.GetParentFootprint().GetPosition().y)
    oa = math.atan2(py - fy, px - fx) if (px, py) != (fx, fy) else 0.0
    if INWARD: oa += math.pi
    angs = sorted(range(48), key=lambda a: abs(((a * math.pi / 24 - oa) + math.pi) % (2 * math.pi) - math.pi))
    ok = None
    for r in [0.55 + 0.15 * i for i in range(46)]:
        for a in angs:
            x, y = px + r * math.cos(a * math.pi / 24), py + r * math.sin(a * math.pi / 24)
            if not (EX0 < x < EX1 and EY0 < y < EY1): continue
            if math.hypot(max(own[0] - x, 0, x - own[2]), max(own[1] - y, 0, y - own[3])) < rv + 0.1: continue
            if not clear(x, y, rv, net, None, same_gap=0.25): continue
            if net in PLANE and not in_plane(net, x, y): continue
            n = max(2, int(r / 0.05))
            if all(clear(px + (x - px) * i / n, py + (y - py) * i / n, w / 2, net, lay) for i in range(n + 1)): ok = (x, y); break
        if ok: break
    if not ok: fail += 1; failed.append(f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}"); continue
    x, y = ok; ni = board.FindNet(net)
    v = pcbnew.PCB_VIA(board); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y))); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetWidth(pcbnew.F_Cu, mm(vd)); v.SetDrill(mm(drill)); v.SetNet(ni); v.SetLocked(True); board.Add(v)
    t = pcbnew.PCB_TRACK(board); t.SetStart(p.GetPosition()); t.SetEnd(pcbnew.VECTOR2I(mm(x), mm(y))); t.SetWidth(mm(w)); t.SetLayer(lay); t.SetNet(ni); t.SetLocked(True); board.Add(t)
    add_via(net, x, y, vd); add_seg(net, lay, px, py, x, y, w); touched[net].append((px, py)); done += 1
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
print(f"pads to fan out: {len(todo)} | stub + via added: {done} | no clear spot: {fail} {failed[:40]}")
