"""Delete floating copper: groups of joined tracks/vias that touch no pad (leftovers of the autorouter). Each one shows up as an open
connection although nothing needs it. Run with KiCad's Python: dangle.py board.kicad_pcb   (edits in place, refills zones)
Kept: any group that touches a pad, and on plane nets any group that contains a via (it may tie pour islands to the plane)."""
import sys, math, collections, pcbnew
board = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; PLANE = {"GND", "+3V3", "VMOT", "+24V"}
bynet = collections.defaultdict(list)
for t in board.GetTracks(): bynet[t.GetNetname()].append(t)
pads = collections.defaultdict(list)
for p in board.GetPads(): pads[p.GetNetname()].append(p)
kill = []; nets = collections.Counter()
for net, items in bynet.items():
    n = len(items); par = list(range(n))
    def find(a):
        while par[a] != a: par[a] = par[par[a]]; a = par[a]
        return a
    cell = collections.defaultdict(list)                 # 1 mm buckets -> (index, layer or None, ax, ay, bx, by, halfwidth)
    geo = []
    for i, t in enumerate(items):
        if t.Type() == pcbnew.PCB_VIA_T: x, y = t.GetPosition().x, t.GetPosition().y; g = (i, None, x, y, x, y, t.GetBoundingBox().GetWidth() / 2)
        else: g = (i, t.GetLayer(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetWidth() / 2)
        geo.append(g); L = math.hypot(g[4] - g[2], g[5] - g[3]); k = max(1, int(L / 500000))
        for s in range(k + 1): cell[(int((g[2] + (g[4] - g[2]) * s / k) // 1000000), int((g[3] + (g[5] - g[3]) * s / k) // 1000000))].append(g)
    def near(g, x, y):
        vx, vy = g[4] - g[2], g[5] - g[3]; L = vx * vx + vy * vy; u = 0 if L == 0 else max(0, min(1, ((x - g[2]) * vx + (y - g[3]) * vy) / L))
        return math.hypot(x - g[2] - u * vx, y - g[3] - u * vy) <= g[6]
    for g in geo:
        for x, y in ((g[2], g[3]), (g[4], g[5])):
            cx, cy = int(x // 1000000), int(y // 1000000)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for h in cell.get((cx + dx, cy + dy), ()):
                        if h[0] != g[0] and (g[1] is None or h[1] is None or g[1] == h[1]) and near(h, x, y): par[find(g[0])] = find(h[0])
    onpad = set(); hasvia = set()
    for g in geo:
        r = find(g[0])
        if g[1] is None: hasvia.add(r)
        for x, y in ((g[2], g[3]), (g[4], g[5])):
            for p in pads[net]:
                if (g[1] is None or p.IsOnLayer(g[1])) and p.HitTest(pcbnew.VECTOR2I(int(x), int(y))): onpad.add(r); break
    for g in geo:
        r = find(g[0])
        if r not in onpad and not (net in PLANE and r in hasvia): kill.append(items[g[0]]); nets[net] += 1
for t in kill: board.Remove(t)
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(sys.argv[1], board)
print(f"floating pieces deleted: {len(kill)} on {len(nets)} nets: {nets.most_common(12)}")
