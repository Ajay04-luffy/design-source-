"""Gate C3: take the +5V_CM5 rail off F.Cu in the CM5 corner. KiCad Python: rail5v.py in.kicad_pcb out.kicad_pcb
The 2 mm F.Cu track (x 297.5, buck to socket top) is replaced by a 4 mm track on In3 (inner copper is thinner: twice the outer
width; In3 sits beside the split power plane and the pair router never uses it). Its path is searched around every via and
through-hole pad that stays (locked or power vias, holes); unlocked signal vias and In3 signal tracks in its way are removed
and re-routed later. 6 vias of 0.6 mm join it to the F.Cu copper at each end, beside pads.
Round 3 (LESSONS 57): run AFTER c3prep.py (the uncoupled pair copper it rips no longer counts as an obstacle). The west column (x < 273)
is closed for a 4 mm band by the HDMI ESD ground vias (U43 / U44, 4 mm apart) next to mounting hole H7; inside the window WIN the rail
may drop to B.Cu at 2.5 mm (outer copper, passes 2.0 mm need) between those vias, with 6 x 0.6 mm vias at each layer change."""
import sys, os, math, heapq, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc
b = pcbnew.LoadBoard(sys.argv[1]); MM, mm = pcbnew.ToMM, pcbnew.FromMM; NET = "+5V_CM5"; W = 4.0; WB = 2.5; G = 0.25
WIN = (266.0, 45.5, 277.0, 55.0)                                   # where the B.Cu section may run (under the HDMI ESD pair)
POWER = ("GND", "+3V3", "+5V", "+24V", "VMOT", "+5V_CM5", "CM5_3V3")
old = [t for t in b.GetTracks() if t.GetNetname() == NET and t.Type() != pcbnew.PCB_VIA_T and t.GetLayer() == pcbnew.F_Cu and MM(t.GetWidth()) >= 1.9
       and abs(MM(t.GetStart().x) - 297.5) < 0.2 and abs(MM(t.GetEnd().x) - 297.5) < 0.2]
old += [t for t in b.GetTracks() if t.GetNetname() == NET and t.Type() == pcbnew.PCB_VIA_T and MM(t.GetPosition().x) > 296.0 and MM(t.GetPosition().y) < 2.5]
for t in old: b.Remove(t)                                          # the F.Cu rail and its two top vias (296.7 / 297.5, 2.15)
print("removed F.Cu rail pieces:", len(old))
# F.Cu copper at the socket end, widened along the top edge so the rail can come down wherever there is room
top = kc.zone(b, NET, "F", kc.rect(262.0, 0.9, 298.5, 3.4), 27, name="cm5 5V top bar")
bot = next(z for z in b.Zones() if z.GetNetname() == NET and z.GetLayer() == pcbnew.F_Cu and "hc" in z.GetZoneName())
X0, Y0, X1, Y1 = 262.0, 0.5, 320.0, 60.0; NX, NY = int((X1 - X0) / G) + 1, int((Y1 - Y0) / G) + 1
keep = []                                                          # (x, y, r): what the rail must go around
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T and t.GetNetname() != NET and (t.IsLocked() or t.GetNetname() in POWER):
        keep.append((MM(t.GetPosition().x), MM(t.GetPosition().y), MM(t.GetWidth(pcbnew.F_Cu)) / 2))
for p in b.GetPads():
    if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) and p.GetNetname() != NET:
        bb = p.GetBoundingBox(); keep.append((MM(bb.GetCenter().x), MM(bb.GetCenter().y), max(MM(bb.GetWidth()), MM(bb.GetHeight())) / 2))
keepB = list(keep)
for p in b.GetPads():                                              # B.Cu section also goes around other nets' B-side SMD pads
    if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.IsOnLayer(pcbnew.B_Cu) and p.GetNetname() != NET:
        bb = p.GetBoundingBox(); keepB.append((MM(bb.GetCenter().x), MM(bb.GetCenter().y), max(MM(bb.GetWidth()), MM(bb.GetHeight())) / 2))
for t in b.GetTracks():                                            # and locked B.Cu tracks (pair-router copper)
    if t.Type() != pcbnew.PCB_VIA_T and t.GetLayer() == pcbnew.B_Cu and t.IsLocked() and t.GetNetname() != NET:
        n = max(1, int(MM(t.GetLength()) / 0.2))
        for k in range(n + 1):
            keepB.append((MM(t.GetStart().x) + (MM(t.GetEnd().x) - MM(t.GetStart().x)) * k / n, MM(t.GetStart().y) + (MM(t.GetEnd().y) - MM(t.GetStart().y)) * k / n, MM(t.GetWidth()) / 2))
def grid(items, R):
    g = bytearray(NX * NY)
    for x, y, r in items:
        for j in range(max(0, int((y - r - R - Y0) / G)), min(NY, int((y + r + R - Y0) / G) + 2)):
            for i in range(max(0, int((x - r - R - X0) / G)), min(NX, int((x + r + R - X0) / G) + 2)):
                if math.hypot(X0 + i * G - x, Y0 + j * G - y) < r + R: g[j * NX + i] = 1
    return g
R = W / 2 + 0.2; blk = grid(keep, R); blkI = bytearray(blk); blkB = grid(keepB, WB / 2 + 0.2)
for j in range(int((WIN[1] - Y0) / G), int((WIN[3] - Y0) / G) + 1):     # inside WIN a cell is open if the 2.5 mm B.Cu band fits
    for i in range(int((WIN[0] - X0) / G), int((WIN[2] - X0) / G) + 1):
        if blk[j * NX + i] and not blkB[j * NX + i]: blk[j * NX + i] = 0
for j in range(NY):                                                # keep the rail along the module's west side (x < 273): the USB
    for i in range(NX):                                            # pairs east of the socket need room for via pairs there
        x, y = X0 + i * G, Y0 + j * G
        if x > 273.0 and 4.5 < y < 51.0: blk[j * NX + i] = 1
for i in range(NX):                                                # board edge
    for j in range(NY):
        if Y0 + j * G < 0.3 + R: blk[j * NX + i] = 1
def inside(z, x, y): return z.Outline().Contains(pcbnew.VECTOR2I(mm(x), mm(y)))
starts = [(i, j) for i in range(NX) for j in range(NY) if not blk[j * NX + i] and Y0 + j * G <= 3.4 and inside(top, X0 + i * G, Y0 + j * G)]
goals = {(i, j) for i in range(NX) for j in range(NY) if not blk[j * NX + i] and inside(bot, X0 + i * G, Y0 + j * G)}
pq = [(0, i, j) for i, j in starts]; best = {(i, j): 0 for i, j in starts}; prev = {}; end = None
while pq:
    g, i, j = heapq.heappop(pq)
    if g > best.get((i, j), 1e9): continue
    if (i, j) in goals: end = (i, j); break
    for di, dj, c in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.42), (1, -1, 1.42), (-1, 1, 1.42), (-1, -1, 1.42)):
        n = (i + di, j + dj)
        if 0 <= n[0] < NX and 0 <= n[1] < NY and not blk[n[1] * NX + n[0]] and g + c < best.get(n, 1e9):
            best[n] = g + c; prev[n] = (i, j); heapq.heappush(pq, (g + c, *n))
assert end, "no 4 mm path for the rail"
path = [end]
while path[-1] in prev: path.append(prev[path[-1]])
path.reverse(); pts = [(X0 + i * G, Y0 + j * G) for i, j in path]
def simp(q):
    out = [q[0]]
    for k in range(1, len(q) - 1):
        (x0, y0), (x1, y1), (x2, y2) = out[-1], q[k], q[k + 1]
        if abs((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) > 1e-9: out.append(q[k])
    out.append(q[-1]); return out
inB = [k for k, (i, j) in enumerate(path) if blkI[j * NX + i]]      # cells only the B.Cu band can pass
OV = 12                                                            # 3 mm of In3 / B.Cu overlap at each change, for the 6 vias
segB = None
if inB:
    a, z = inB[0] - OV, inB[-1] + OV
    assert a > 0 and z < len(path) - 1, "B.Cu section reaches a rail end"
    segB = (a, z); piecesI = [simp(pts[:inB[0]]), simp(pts[inB[-1] + 1:])]; pieceB = simp(pts[a:z + 1])
else: piecesI = [simp(pts)]; pieceB = None
piecesI[-1] += [(piecesI[-1][-1][0], 57.8), (306.0, 57.8)]          # run on inside the capacitor bar, where the joining vias have room
keep_pts = piecesI[0]                                               # top end of the rail (start of the top via search below)
print("rail path In3:", [[(round(x, 2), round(y, 2)) for x, y in q] for q in piecesI], "B.Cu:", [(round(x, 2), round(y, 2)) for x, y in pieceB] if pieceB else None)
rail = [t for q in piecesI for t in kc.track(b, NET, "In3", q, W)]
railB = kc.track(b, NET, "B", pieceB, WB) if pieceB else []
# clear what is in its way (signals only; they are re-routed afterwards)
def near_rail(x, y, r):
    return any(t.HitTest(pcbnew.VECTOR2I(mm(x), mm(y)), mm(r + W / 2 + 0.2)) for t in rail) or \
           any(t.HitTest(pcbnew.VECTOR2I(mm(x), mm(y)), mm(r + WB / 2 + 0.2)) for t in railB)
gone = []
for t in b.GetTracks():
    if t.GetNetname() == NET or t.IsLocked(): continue
    if t.Type() == pcbnew.PCB_VIA_T:
        if near_rail(MM(t.GetPosition().x), MM(t.GetPosition().y), MM(t.GetWidth(pcbnew.F_Cu)) / 2): gone.append(t)
    elif t.GetLayer() == pcbnew.B_Cu and railB:
        n = max(1, int(MM(t.GetLength()) / 0.2))
        if any(any(r.HitTest(pcbnew.VECTOR2I(mm(MM(t.GetStart().x) + (MM(t.GetEnd().x) - MM(t.GetStart().x)) * k / n), mm(MM(t.GetStart().y) + (MM(t.GetEnd().y) - MM(t.GetStart().y)) * k / n)), mm(MM(t.GetWidth()) / 2 + WB / 2 + 0.2)) for r in railB) for k in range(n + 1)): gone.append(t)
    elif t.GetLayer() == pcbnew.In3_Cu:
        n = max(1, int(MM(t.GetLength()) / 0.2))
        if any(near_rail(MM(t.GetStart().x) + (MM(t.GetEnd().x) - MM(t.GetStart().x)) * k / n, MM(t.GetStart().y) + (MM(t.GetEnd().y) - MM(t.GetStart().y)) * k / n, MM(t.GetWidth()) / 2) for k in range(n + 1)): gone.append(t)
for t in gone: b.Remove(t)
print("signal items removed from the rail's way:", len(gone), sorted({t.GetNetname() for t in gone})[:40])
# 6 vias at each end, on the rail, inside the F.Cu copper, beside pads
placed = []
def ok_via(x, y, z, on=None):
    if z is not None and not inside(z, x, y): return False
    for grp, w in (on or [(rail, W)]):
        if not any(t.HitTest(pcbnew.VECTOR2I(mm(x), mm(y)), mm(w / 2 - 0.35)) for t in grp): return False
    for q in b.GetPads():
        bb = q.GetBoundingBox()
        if MM(bb.GetLeft()) - 0.47 < x < MM(bb.GetRight()) + 0.47 and MM(bb.GetTop()) - 0.47 < y < MM(bb.GetBottom()) + 0.47: return False
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T and math.hypot(MM(t.GetPosition().x) - x, MM(t.GetPosition().y) - y) < 0.3 + MM(t.GetWidth(pcbnew.F_Cu)) / 2 + 0.2: return False
        if t.Type() != pcbnew.PCB_VIA_T and t.GetNetname() != NET and t.HitTest(pcbnew.VECTOR2I(mm(x), mm(y)), mm(0.5 + MM(t.GetWidth()) / 2)): return False
    return all(math.hypot(x - v[0], y - v[1]) >= 1.0 for v in placed)
def six(z, xs, ys):
    got = []
    for y in ys:
        for x in xs:
            if len(got) < 6 and ok_via(x, y, z): got.append((x, y)); placed.append((x, y))
    return got
sx, sy = keep_pts[0]; ex, ey = keep_pts[-1]
tv = six(top, [sx + d for d in (0.0, -1.0, 1.0, -2.0, 2.0, -0.5, 0.5, -1.5, 1.5)], [sy, sy - 0.9])     # within 1 mm of the In3 centre line: hc_check
#   erodes the 4 mm inner band to its centre line at the 2 mm need, and a via cluster counts only if it touches that line (LESSONS 57)
bv = six(bot, [306.0 - 0.5 * d for d in range(20)], [57.1, 58.4, 57.75])
mv = []                                                             # In3 <-> B.Cu changes: 6 vias in each 3 mm overlap
if segB:
    for lo, hi in ((segB[0], inB[0] - 1), (inB[-1] + 1, segB[1])):
        got = []
        for k in range(lo, hi + 1, 2):
            (xa, ya), (xb, yb) = pts[max(k - 1, 0)], pts[min(k + 1, len(pts) - 1)]
            d = math.hypot(xb - xa, yb - ya) or 1; nx, ny = -(yb - ya) / d, (xb - xa) / d
            for o in (-0.5, 0.5, 0.0):
                x, y = pts[k][0] + o * nx, pts[k][1] + o * ny
                if len(got) < 6 and ok_via(x, y, None, [(rail, W), (railB, WB)]): got.append((x, y)); placed.append((x, y))
        mv.append(got)
print("vias top", tv, "bottom", bv, "layer changes", mv)
assert len(tv) == 6 and len(bv) == 6 and all(len(g) == 6 for g in mv), "not enough clear via spots"
for x, y in tv + bv + [v for g in mv for v in g]: kc.via(b, NET, x, y, 0.6, 0.3)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[2], b); print("saved")
