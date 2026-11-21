"""Widen the tracks of high-current and power nets as far as the neighbouring copper allows. Run with KiCad's Python:
    fatten.py board.kicad_pcb   (edits in place, refills zones, prints length-weighted results per net class)
The autorouter drew these nets with thin tracks so they would fit; this takes back the width wherever there is room.
shortcut: straight widening only (no copper areas, no extra vias); narrow spots that remain are listed for the layout engineer."""
import sys, math, collections, pcbnew
BRD = sys.argv[1]; board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM
TARGET = {"HighCurrent": 1.5, "Power": 0.8}; GAP = 0.2; CELL = 2.0
grid = collections.defaultdict(list)             # obstacle = [net, layer or None, kind, data]
def put(o, x0, y0, x1, y1):
    for cx in range(int((x0 - 2) // CELL), int((x1 + 2) // CELL) + 1):
        for cy in range(int((y0 - 2) // CELL), int((y1 + 2) // CELL) + 1): grid[(cx, cy)].append(o)
for p in board.GetPads():
    b = p.GetBoundingBox(); r = (MM(b.GetLeft()), MM(b.GetTop()), MM(b.GetRight()), MM(b.GetBottom()))
    lay = None if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD else (pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu)
    put([p.GetNetname(), lay, "r", r], *r)
segs = []
for t in board.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T:
        x, y, r = MM(t.GetPosition().x), MM(t.GetPosition().y), MM(t.GetBoundingBox().GetWidth()) / 2
        put([t.GetNetname(), None, "c", (x, y, r)], x - r, y - r, x + r, y + r)
    else:
        d = [MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y), MM(t.GetWidth()) / 2]
        o = [t.GetNetname(), t.GetLayer(), "s", d]; put(o, min(d[0], d[2]), min(d[1], d[3]), max(d[0], d[2]), max(d[1], d[3])); segs.append((t, o))
def dist(o, x, y):
    k, d = o[2], o[3]
    if k == "c": return math.hypot(x - d[0], y - d[1]) - d[2]
    if k == "r": return math.hypot(max(d[0] - x, 0, x - d[2]), max(d[1] - y, 0, y - d[3]))
    ax, ay, bx, by, hw = d; vx, vy = bx - ax, by - ay; L = vx * vx + vy * vy
    u = 0 if L == 0 else max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / L))
    return math.hypot(x - ax - u * vx, y - ay - u * vy) - hw
def room(o):
    """largest half-width this segment can have: distance to the nearest other-net copper on its layer, minus GAP."""
    ax, ay, bx, by, _ = o[3]; n = max(1, int(math.hypot(bx - ax, by - ay) / 0.2)); best = 9.0
    for k in range(n + 1):
        x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
        for q in grid[(int(x // CELL), int(y // CELL))]:
            if q[0] != o[0] and (q[1] is None or q[1] == o[1]): best = min(best, dist(q, x, y))
    return best - GAP
stat = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0]); thin = collections.defaultdict(float)     # class -> length, width*length before, after, length below half target
for t, o in segs:
    cls = t.GetNetClassName()
    if cls not in TARGET: continue
    L = MM(t.GetLength()); w0 = o[3][4] * 2; w = max(w0, min(TARGET[cls], math.floor(room(o) * 2 / 0.05) * 0.05))
    if w > w0 + 0.01: o[3][4] = w / 2; t.SetWidth(mm(w))
    s = stat[cls]; s[0] += L; s[1] += w0 * L; s[2] += w * L
    if w < TARGET[cls] / 2: s[3] += L; thin[o[0]] += L
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
for c, (L, a, b, th) in stat.items(): print(f"{c}: {L:.0f} mm of track, mean width {a / L:.2f} -> {b / L:.2f} mm, still under {TARGET[c] / 2} mm: {th:.0f} mm")
print("worst nets (mm still thin):", sorted(((round(v), k) for k, v in thin.items()), reverse=True)[:25])
