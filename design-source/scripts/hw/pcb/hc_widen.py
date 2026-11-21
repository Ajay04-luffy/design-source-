"""Widen the tracks of high-current nets in place, each segment to the largest width that keeps 0.2 mm to other-net copper.
Run with KiCad's Python: hc_widen.py board.kicad_pcb out.json   (edits in place; out.json = per net: narrowest and widest segment, length)
shortcut: clearance is tested on sample points every 0.1 mm against pads, vias and tracks (not zone fills, which re-fill around); DRC is the real check."""
import sys, re, json, math, collections, pcbnew
BRD, OUT = sys.argv[1], sys.argv[2]; board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM; CELL = 2.0; CLR = 0.2
HC = re.compile(r"^M\d+_O[AB][12]$|^M\d+_RS[AB]$|^(VIN|VMOT)_(RAW|F|P|S)$|^HE\d_[PN]$|^\+24V_(HTR|CAN|CAN_SW)$|^B\w+_SW$|^BRK_[RM]$|^\+12V_FAN$|^FAN\d_N$")
WIDTHS = [1.5, 1.2, 1.0, 0.8, 0.6, 0.5, 0.4, 0.3, 0.25, 0.2]
grid = collections.defaultdict(list)
def put(o, x0, y0, x1, y1):
    for cx in range(int((x0 - 1) // CELL), int((x1 + 1) // CELL) + 1):
        for cy in range(int((y0 - 1) // CELL), int((y1 + 1) // CELL) + 1): grid[(cx, cy)].append(o)
for p in board.GetPads():
    b = p.GetBoundingBox(); r = (MM(b.GetLeft()), MM(b.GetTop()), MM(b.GetRight()), MM(b.GetBottom()))
    lay = (pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu) if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD else None
    put((p.GetNetname(), lay, "r", r), *r)
segs = []
for t in board.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T:
        x, y, d = MM(t.GetPosition().x), MM(t.GetPosition().y), MM(t.GetBoundingBox().GetWidth()); put((t.GetNetname(), None, "c", (x, y, d / 2)), x - d / 2, y - d / 2, x + d / 2, y + d / 2)
    else:
        x0, y0, x1, y1, w = MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y), MM(t.GetWidth())
        put((t.GetNetname(), t.GetLayer(), "s", (x0, y0, x1, y1, w / 2)), min(x0, x1) - w, min(y0, y1) - w, max(x0, x1) + w, max(y0, y1) + w)
        if HC.match(t.GetNetname()): segs.append((t, x0, y0, x1, y1, w))
def dist(o, x, y):
    k, d = o[2], o[3]
    if k == "c": return math.hypot(x - d[0], y - d[1]) - d[2]
    if k == "r": return math.hypot(max(d[0] - x, 0, x - d[2]), max(d[1] - y, 0, y - d[3]))
    ax, ay, bx, by, hw = d; vx, vy = bx - ax, by - ay; L = vx * vx + vy * vy
    u = 0 if L == 0 else max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / L))
    return math.hypot(x - ax - u * vx, y - ay - u * vy) - hw
bb = board.GetBoardEdgesBoundingBox(); E = (MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom()))
stat = collections.defaultdict(lambda: [9, 0, 0.0]); n = 0
for t, x0, y0, x1, y1, w in segs:
    net, lay = t.GetNetname(), t.GetLayer(); L = math.hypot(x1 - x0, y1 - y0); k = max(1, int(L / 0.1)); free = 9.0
    for i in range(k + 1):
        x, y = x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k
        free = min(free, x - E[0] - 0.4, y - E[1] - 0.4, E[2] - x - 0.4, E[3] - y - 0.4)
        for cx in (int((x - 1) // CELL), int((x + 1) // CELL)):
            for cy in (int((y - 1) // CELL), int((y + 1) // CELL)):
                for o in grid.get((cx, cy), ()):
                    if o[0] != net and (o[1] is None or o[1] == lay):
                        d = dist(o, x, y)      # a neighbouring high-current track may be widened too: share the gap between centre lines
                        free = min(free, (d + o[3][4] - CLR) / 2 if o[2] == "s" and HC.match(o[0]) else d - CLR)
    nw = next((c for c in WIDTHS if c / 2 <= free), None)
    if nw and nw > w + 1e-6: t.SetWidth(mm(nw)); w = nw; n += 1
    s = stat[net]; s[0] = min(s[0], w); s[1] = max(s[1], w); s[2] += L
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
json.dump({k: [v[0], v[1], round(v[2], 1)] for k, v in sorted(stat.items())}, open(OUT, "w"), indent=0)
c = collections.Counter(v[0] for v in stat.values())
print(f"segments widened: {n} of {len(segs)} | nets by narrowest segment (mm: count): {sorted(c.items())}")
