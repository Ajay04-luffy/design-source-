"""Search a spot for a 22-pin FPC connector (AFC07-S22ECA footprint) that meets the CM5 mechanical rules. KiCad Python:
    fpc_spot.py board.kicad_pcb REF [x0 y0 x1 y1]       (prints the best spots; changes nothing)
Rules (coordinator, Gate R1b): no pad, body or courtyard within 3.5 mm of the centre of H5-H8 (M2.5 washer / standoff), no body under
the CM5 module, the cable opening (side opposite the contacts: the actuator band of the footprint's silkscreen) faces a free strip of
cable width x 10 mm, or the board edge. Module outline: CM5 is 55 x 40 mm with its 4 holes 3.5 mm in from each edge (48 x 33 mm
pattern, Raspberry Pi CM5 datasheet mechanical drawing); the holes H5-H8 on this board are 48 x 33 mm apart, so the outline is the hole
rectangle grown by 3.5 mm. Body = footprint silkscreen box (local x +-8.31, y -1.26..4.91) plus pads; other parts = their courtyard
bounding boxes on the same side, and through-hole pads. shortcut: bounding boxes only; DRC on the placed board is the real check."""
import sys, math, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); REF = sys.argv[2]; MM = pcbnew.ToMM
X0, Y0, X1, Y1 = map(float, sys.argv[3:7]) if len(sys.argv) > 6 else (236.0, 0.0, 338.0, 121.0)
holes = [(MM(f.GetPosition().x), MM(f.GetPosition().y)) for f in b.GetFootprints() if f.GetReference() in ("H5", "H6", "H7", "H8")]
hx, hy = sorted({h[0] for h in holes}), sorted({h[1] for h in holes})
MOD = (hx[0] - 3.5, hy[0] - 3.5, hx[-1] + 3.5, hy[-1] + 3.5)
eb = b.GetBoardEdgesBoundingBox(); EDGE = (MM(eb.GetLeft()), MM(eb.GetTop()), MM(eb.GetRight()), MM(eb.GetBottom()))
me = b.FindFootprintByReference(REF)
# local frame (rotation 0): contacts toward -y (pads to y -1.84), opening (actuator band y 3.66-4.91) toward +y
# body box incl. pads in the local frame (pads measured, silkscreen box from the footprint file)
BODY = (-8.6, -1.9, 8.6, 4.91)
CAB = 7.0                                                          # half of 14 mm: 12 mm cable (22 x 0.5 mm FFC, assumed) + 1 mm each side (R1c)
obst = []
for f in b.GetFootprints():
    r = f.GetReference()
    if r == REF or r in ("H5", "H6", "H7", "H8"): continue           # those four: the 3.5 mm rule below (other holes: courtyard)
    c = f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd)
    if c.OutlineCount():
        bb = c.BBox(); obst.append((r, "B" if f.IsFlipped() else "F", (MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom()))))
    for p in f.Pads():
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
            bb = p.GetBoundingBox(); obst.append((r, "PTH", (MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom()))))
def box(cx, cy, rot, lb):
    a = math.radians(rot); pts = [(lb[0], lb[1]), (lb[2], lb[1]), (lb[2], lb[3]), (lb[0], lb[3])]
    w = [(cx + x * math.cos(a) + y * math.sin(a), cy - x * math.sin(a) + y * math.cos(a)) for x, y in pts]   # KiCad: y down, ccw degrees
    return (min(p[0] for p in w), min(p[1] for p in w), max(p[0] for p in w), max(p[1] for p in w))
hit = lambda a, c, g=0.0: a[0] < c[2] + g and c[0] < a[2] + g and a[1] < c[3] + g and c[1] < a[3] + g
def dbox(bx, x, y): return math.hypot(max(bx[0] - x, 0, x - bx[2]), max(bx[1] - y, 0, y - bx[3]))
res = []
for rot in (0, 90, 180, 270):
    for i in range(int((X1 - X0) / 0.5) + 1):
        for j in range(int((Y1 - Y0) / 0.5) + 1):
            cx, cy = X0 + i * 0.5, Y0 + j * 0.5
            bx = box(cx, cy, rot, BODY)
            if bx[0] < EDGE[0] + 0.3 or bx[1] < EDGE[1] + 0.3 or bx[2] > EDGE[2] - 0.3 or bx[3] > EDGE[3] - 0.3: continue
            if min(dbox(bx, *h) for h in holes) < 3.5: continue
            if hit(bx, MOD): continue
            if any(hit(bx, o[2], 0.25) for o in obst if o[1] in ("F", "PTH")): continue
            cab = box(cx, cy, rot, (-CAB, 4.91, CAB, 14.91))                       # cable strip, 10 mm in front of the opening
            cl = (max(cab[0], EDGE[0]), max(cab[1], EDGE[1]), min(cab[2], EDGE[2]), min(cab[3], EDGE[3]))
            if cl[0] < cl[2] and cl[1] < cl[3] and (any(hit(cl, o[2]) for o in obst if o[1] in ("F", "PTH")) or hit(cl, MOD)): continue
            # cost: distance from the contact side to the DSI lanes at J58 (x 275-281, y 42.5)
            con = box(cx, cy, rot, (-5.5, -1.9, 5.5, -1.0)); kx, ky = (con[0] + con[2]) / 2, (con[1] + con[3]) / 2
            under = [o[0] for o in obst if o[1] == "B" and hit(bx, o[2])]
            res.append((round(math.hypot(kx - 278.0, ky - 42.5), 1), cx, cy, rot, round(min(dbox(bx, *h) for h in holes), 2), under[:6]))
if len(sys.argv) > 9:                                                  # explain one spot: fpc_spot.py board REF x0 y0 x1 y1 cx cy rot
    cx, cy, rot = float(sys.argv[7]), float(sys.argv[8]), int(sys.argv[9]); bx = box(cx, cy, rot, BODY); cab = box(cx, cy, rot, (-CAB, 4.91, CAB, 14.91))
    print("body", [round(v, 2) for v in bx], "cable strip", [round(v, 2) for v in cab], "hole gap", round(min(dbox(bx, *h) for h in holes), 2), "under module", hit(bx, MOD))
    print("blocking body:", sorted({o[0] for o in obst if o[1] in ("F", "PTH") and hit(bx, o[2], 0.25)}), "| blocking cable:", sorted({o[0] for o in obst if o[1] in ("F", "PTH") and hit(cab, o[2])}))
    sys.exit()
res.sort()
print("module outline (from holes):", MOD, "| board", EDGE, "| spots found:", len(res))
seen = []
for r in res:
    if any(abs(r[1] - s[1]) < 4 and abs(r[2] - s[2]) < 4 and r[3] == s[3] for s in seen): continue
    seen.append(r); print("dist to DSI pins %5.1f | centre %.1f, %.1f rot %d | nearest hole-centre gap %.2f | B-side parts under: %s" % (r[0], r[1], r[2], r[3], r[4], r[5]))
    if len(seen) >= 15: break
