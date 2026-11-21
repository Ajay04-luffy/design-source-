"""Make the board bigger without re-routing: insert a strip of empty space ("seam") beside a chip's pad row, across the whole board.
Run with KiCad's Python:  seam.py board.kicad_pcb REF SIDES DELTA      e.g.  seam.py b.kicad_pcb U11 LRTB 1.6   (edits in place)
A seam for side L/R is a top-to-bottom path that passes 0.1-2.6 mm outside the pad row of REF and elsewhere wanders (within 15 mm) so that it
never cuts a footprint or a via. Everything on the far side of the path moves DELTA mm away. A track that crosses a vertical part of the path
gets a straight piece DELTA long inserted, so all existing routing stays valid and the strip is free on every layer except for those straight
crossings. A track that crosses a sideways step of the path cannot be kept and is deleted (reported; re-route it afterwards with maze.py).
T/B seams are the same with x and y swapped. Zones, board outline and drawings are stretched the same way; zones are refilled."""
import sys, math, heapq, collections, pcbnew
BRD, REF, SIDES, DELTA = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM; G = 0.1; WANDER = 15.0; D = mm(DELTA)

def one_seam(side):
    sw = side in "TB"                                           # swap axes: u runs across the seam, v along it
    U = (lambda p: (MM(p.y), MM(p.x))) if sw else (lambda p: (MM(p.x), MM(p.y)))
    def moved(p, far): return pcbnew.VECTOR2I(p.x, p.y + D) if (sw and far) else pcbnew.VECTOR2I(p.x + D, p.y) if far else pcbnew.VECTOR2I(p.x, p.y)
    def ubox(bb):
        a, b = U(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop())), U(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom())); return a[0], a[1], b[0], b[1]
    def padbox(fp):
        bs = [ubox(p.GetBoundingBox()) for p in fp.Pads()]
        return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)) if bs else None
    fps = [(fp, padbox(fp)) for fp in board.GetFootprints()]
    tb = next(b for fp, b in fps if fp.GetReference() == REF)
    lo, hi = (tb[0] - 2.6, tb[0] - 0.1) if side in "LT" else (tb[2] + 0.1, tb[2] + 2.6)       # band the seam must use beside the chip
    e = ubox(board.GetBoardEdgesBoundingBox()); U0, V0 = lo - WANDER, e[1] - 1.0
    NI, NJ = int((hi + WANDER - U0) / G) + 1, int((e[3] + 1.0 - V0) / G) + 1
    hard = bytearray(NI * NJ); trk = bytearray(NI * NJ)
    def mark(arr, u0, v0, u1, v1):
        i0, i1 = max(0, int((u0 - U0) / G)), min(NI - 1, int((u1 - U0) / G)); j0, j1 = max(0, int((v0 - V0) / G)), min(NJ - 1, int((v1 - V0) / G))
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1): arr[j * NI + i] = 1
    for fp, b in fps:
        if b: mark(hard, b[0] - 0.05, b[1] - 0.05, b[2] + 0.05, b[3] + 0.05)
    tracks = [t for t in board.GetTracks()]
    for t in tracks:
        if t.Type() == pcbnew.PCB_VIA_T:
            u, v = U(t.GetPosition()); r = MM(t.GetBoundingBox().GetWidth()) / 2 + 0.05; mark(hard, u - r, v - r, u + r, v + r)
        else:
            (a, b), (c, d) = U(t.GetStart()), U(t.GetEnd()); n = max(1, int(math.hypot(c - a, d - b) / (G / 2)))
            if max(a, c) < U0 or min(a, c) > U0 + NI * G: continue
            for k in range(n + 1): mark(trk, a + (c - a) * k / n, b + (d - b) * k / n, a + (c - a) * k / n, b + (d - b) * k / n)
    jf0, jf1 = int((tb[1] - V0) / G), int((tb[3] - V0) / G); if0, if1 = int((lo - U0) / G), int((hi - U0) / G)
    ok = lambda i, j: 0 <= i < NI and not hard[j * NI + i] and (not (jf0 <= j <= jf1) or if0 <= i <= if1)
    best = {}; prev = {}; pq = []
    for i in range(NI):
        if ok(i, 0): best[i] = 0; heapq.heappush(pq, (0, i))
    end = None
    while pq:
        g, s = heapq.heappop(pq)
        if g > best.get(s, 1e18): continue
        j, i = divmod(s, NI)
        if j == NJ - 1: end = s; break
        if ok(i, j + 1) and g + 1 < best.get(s + NI, 1e18): best[s + NI] = g + 1; prev[s + NI] = s; heapq.heappush(pq, (g + 1, s + NI))
        for di in (-1, 1):
            ni = i + di
            if not ok(ni, j) or any(hard[jj * NI + ni] for jj in range(max(0, j - 3), min(NJ, j + 4))): continue
            c = g + 2 + 30 * sum(trk[jj * NI + ni] for jj in range(max(0, j - 1), min(NJ, j + 2)))
            if c < best.get(j * NI + ni, 1e18): best[j * NI + ni] = c; prev[j * NI + ni] = s; heapq.heappush(pq, (c, j * NI + ni))
    if end is None:
        jm = max(k // NI for k in best); blk = [(fp.GetReference(), round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1)) for fp, b in fps if b and b[1] <= V0 + (jm + 1.5) * G <= b[3] and b[2] > U0 and b[0] < U0 + NI * G]
        return f"{side}: no path; reached v={V0 + jm * G:.1f} (chip v {tb[1]:.1f}..{tb[3]:.1f}, band u {lo:.1f}..{hi:.1f}); footprints across the next row: {blk}"
    xs = [0.0] * NJ; s = end
    while True:
        j, i = divmod(s, NI)
        if xs[j] == 0.0: xs[j] = U0 + (i + 0.5) * G                # column where the path leaves row j
        if s not in prev: break
        s = prev[s]
    row = lambda v: min(NJ - 1, max(0, int((v - V0) / G)))
    far = lambda u, v: u > xs[row(v)]
    umin, umax = min(xs), max(xs); cut = []; add = []
    for t in tracks:
        if t.Type() == pcbnew.PCB_VIA_T:
            if far(*U(t.GetPosition())): t.SetPosition(moved(t.GetPosition(), True))
            continue
        s0, s1 = t.GetStart(), t.GetEnd(); (a, b), (c, d) = U(s0), U(s1)
        if min(a, c) > umax: t.SetStart(moved(s0, True)); t.SetEnd(moved(s1, True)); continue
        if max(a, c) < umin: continue
        n = max(1, int(math.hypot(c - a, d - b) / 0.04)); pts = [(s0.x + (s1.x - s0.x) * k / n, s0.y + (s1.y - s0.y) * k / n) for k in range(n + 1)]
        fl = [far(*U(pcbnew.VECTOR2I(int(x), int(y)))) for x, y in pts]; bad = False; poly = [moved(pcbnew.VECTOR2I(int(pts[0][0]), int(pts[0][1])), fl[0])]
        for k in range(n):
            if fl[k] != fl[k + 1]:
                ra, rb = row(U(pcbnew.VECTOR2I(int(pts[k][0]), int(pts[k][1])))[1]), row(U(pcbnew.VECTOR2I(int(pts[k + 1][0]), int(pts[k + 1][1])))[1])
                if xs[ra] != xs[rb]: bad = True; break               # crosses a sideways step of the seam
                poly += [moved(pcbnew.VECTOR2I(int(pts[k][0]), int(pts[k][1])), fl[k]), moved(pcbnew.VECTOR2I(int(pts[k + 1][0]), int(pts[k + 1][1])), fl[k + 1])]
        if bad: cut.append(t); continue
        poly.append(moved(pcbnew.VECTOR2I(int(pts[n][0]), int(pts[n][1])), fl[n]))
        t.SetStart(poly[0]); t.SetEnd(poly[1])
        for p, q in zip(poly[1:], poly[2:]):
            if p.x == q.x and p.y == q.y: continue
            nt = pcbnew.PCB_TRACK(board); nt.SetStart(p); nt.SetEnd(q); nt.SetWidth(t.GetWidth()); nt.SetLayer(t.GetLayer()); nt.SetNet(t.GetNet()); add.append(nt)
    nets = sorted({t.GetNetname() for t in cut})
    for t in cut: board.Remove(t)
    for t in add: board.Add(t)
    for fp, b in fps:
        if b and far((b[0] + b[2]) / 2, (b[1] + b[3]) / 2): fp.SetPosition(moved(fp.GetPosition(), True))
        elif not b and far(*U(fp.GetPosition())): fp.SetPosition(moved(fp.GetPosition(), True))
    for z in board.Zones():
        o = z.Outline()
        for k in range(o.TotalVertices()):
            p = o.CVertex(k)
            if far(*U(p)): o.SetVertex(k, moved(pcbnew.VECTOR2I(p.x, p.y), True))
        z.UnFill()
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_SHAPE) and d.GetShape() in (pcbnew.SHAPE_T_SEGMENT, pcbnew.SHAPE_T_RECT):
            a, b = d.GetStart(), d.GetEnd(); d.SetStart(moved(a, far(*U(a)))); d.SetEnd(moved(b, far(*U(b))))
        elif far(*U(d.GetPosition())): d.Move(moved(pcbnew.VECTOR2I(0, 0), True))
    steps = sum(1 for j in range(1, NJ) if xs[j] != xs[j - 1])
    return f"{side}: seam ok, {steps} sideways steps, pieces inserted {len(add)}, tracks deleted {len(cut)} on nets {nets}"

for side in SIDES: print(REF, one_seam(side))
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
bb = board.GetBoardEdgesBoundingBox(); print(f"board now {MM(bb.GetWidth()):.1f} x {MM(bb.GetHeight()):.1f} mm")
