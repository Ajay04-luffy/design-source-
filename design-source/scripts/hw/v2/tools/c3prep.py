"""Gate C3 preparation, run BEFORE rail5v.py (round 3: the rail search must not count the copper ripped here). KiCad Python: c3prep.py in.kicad_pcb out.kicad_pcb
1. display connector J63 on the top board edge east of the +5V_CM5 bar, cable opening facing the edge, contacts facing the module
   (R1b: 3.5 mm from every CM5 hole centre, no body under the module outline 263-318 x 7-47; the spot west of the module failed
   both, LESSONS 64), its fuse, capacitor and I2C pull-ups on the back under it; J62's fuse F16 to the back to make room.
2. rip: every fast pair that is not a coupled pair yet (all copper of those nets, except the MCU's own escape stubs of USB_MCU),
   the display nets, and every unlocked signal track / via inside the corner box (the single tracks that walled the pairs in).
   Kept: the coupled camera pairs CAM_D0 / CAM_D3 / CAM_C and the USB-A ESD-to-jack pair legs (locked pair-router copper)."""
import sys, re, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM, mm = pcbnew.ToMM, pcbnew.FromMM
BOX = (262.0, 0.0, 338.5, 121.0)
inb = lambda x, y: BOX[0] <= x <= BOX[2] and BOX[1] <= y <= BOX[3]
CLUSTER = (177.4, 108.4, 214.6, 145.6)                               # processor cluster (placement.json): nothing in it is ever ripped (R1c)
incl = lambda t: any(CLUSTER[0] <= MM(p.x) <= CLUSTER[2] and CLUSTER[1] <= MM(p.y) <= CLUSTER[3]
                     for p in ([t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]))
KEEP = re.compile(r"^(GND|\+.*|VMOT.*|VIN_.*|CM5_3V3|V3IN|VBUS_C|USBA\d_VBUS|HDMI_5V.*|CAM_3V3|B\w*_(SW|BST|FB|COMP|EN|RT|RC|SS)|BRK_.*|HE\d_.*|CAN[HL]|RGB_5V)$")   # CAN: a pair, kept whole (R1b)
PAIRS = re.compile(r"^(DSI_D\d|DSI_C|HDMI_D\d|HDMI_CK|CAM_D\d|CAM_C)[PN]$|^(CM5_OTG|CM5_USB|HUB1|USBA\d|USBC|USBX|USB_MCU)_D[PM]$")
COUPLED = re.compile(r"^(CAM_D0|CAM_D3|CAM_C)[PN]$")
pt = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))
def place(r, x, y, rot, side):
    f = b.FindFootprintByReference(r)
    if (side == "B") != f.IsFlipped(): f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    f.SetPosition(pt(x, y)); f.SetOrientationDegrees(rot)
place("J63", 308.0, 5.0, 180, "F")       # found by tools/fpc_spot.py: body 299.4-316.6 x 0.09-6.9, 3.6 mm from H6's centre
place("F16", 256.5, 31.5, 90, "B")
place("F17", 299.0, 2.3, 0, "B"); place("C400", 303.3, 2.5, 0, "B")   # back side under J63, clear of its ground-via row (y ~5)
place("R421", 306.8, 2.3, 0, "B"); place("R422", 310.0, 2.3, 0, "B")
# J62's cable opening (west, x 254.59) needs a free strip 10 mm deep x 14 mm wide (12 mm cable + 1 mm each side): JP4 (TH1 jumper)
# 1.13 mm west, JP5 (TH2 jumper) turned and moved north, the clamps D69 (TH2) and D65 (BLT_SIG) south of the strip (R1c, LESSONS 70).
# Their pad stubs are ripped back to the first junction / via (stub_rip) and re-routed by c3_run.sh.
J62MOVE = {"JP4": (242.4, 13.79, 0, "F"), "JP5": (249.6, 10.5, 90, "F"), "D69": (247.5, 30.6, -90, "F"), "D65": (243.9, 37.2, -90, "F")}
oldpads = [(p.GetNetname(), p.GetBoundingBox()) for r in J62MOVE for p in b.FindFootprintByReference(r).Pads()]
for r, (x, y, rot, side) in J62MOVE.items(): place(r, x, y, rot, side)
# heater output HE0_P: its F.Cu area (x 113.72-117.33) fills only 3.45 mm wide beside the LED_HE0 via at 113.4, 17.8 (need 3.5);
# its east edge moves to 117.7 (still 0.57 mm from the HE0_N via at 118.27, 1.4 mm from the HE0_N area). LESSONS 57.
he = next(z for z in b.Zones() if z.GetZoneName() == "hc HE0_P")
o = he.Outline()
for k in range(o.TotalVertices()):
    v = o.CVertex(k)
    if abs(MM(v.x) - 117.33) < 0.02: o.SetVertex(k, pcbnew.VECTOR2I(mm(117.7), v.y))
dead = []
for t in b.GetTracks():                                              # F16's old copper on F (it moved to the back)
    if t.GetNetname() in ("CAM_3V3", "CM5_3V3") and not t.GetLayer() in (pcbnew.In1_Cu, pcbnew.In6_Cu):
        q = t.GetPosition() if t.Type() == pcbnew.PCB_VIA_T else t.GetStart()
        if 259.0 < MM(q.x) < 263.5 and 29.0 < MM(q.y) < 35.0: dead.append(t)
for t in b.GetTracks():
    if t in dead: continue
    n = t.GetNetname()
    if PAIRS.search(n):
        if COUPLED.search(n): continue
        if n.startswith("USBA") and t.IsLocked(): continue                       # ESD-to-jack pair legs
        if incl(t): continue                                                    # USB_MCU's escape inside the cluster stays exactly as it was
        dead.append(t); continue
    if n.startswith("DSI_"): dead.append(t); continue                          # display connector moved: its other nets too
    if KEEP.search(n) or t.IsLocked(): continue
    ps = [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
    if all(inb(MM(p.x), MM(p.y)) for p in ps): dead.append(t)
def stub_rip(net, bb):
    """the track chain of this net from the old pad up to the first junction, via or pad (same layer)"""
    tr = [t for t in b.GetTracks() if t.GetNetname() == net and t.Type() != pcbnew.PCB_VIA_T and t not in dead]
    key = lambda p: (round(MM(p.x), 3), round(MM(p.y), 3))
    ends = {}
    for t in tr:
        for p in (t.GetStart(), t.GetEnd()): ends.setdefault((t.GetLayer(), key(p)), []).append(t)
    stops = {key(v.GetPosition()) for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == net}
    stops |= {key(q.GetPosition()) for q in b.GetPads() if q.GetNetname() == net}
    out = []; todo = [t for t in tr if bb.Contains(t.GetStart()) or bb.Contains(t.GetEnd())]
    while todo:
        t = todo.pop()
        if t in out: continue
        out.append(t)
        for p in (t.GetStart(), t.GetEnd()):
            if bb.Contains(p): continue
            k = key(p); nb = [u for u in ends.get((t.GetLayer(), k), []) if u is not t]
            if k not in stops and len(nb) == 1: todo.append(nb[0])
    return out
chain = [t for n, bb in oldpads if n for t in stub_rip(n, bb)]
dead += [t for t in {id(t): t for t in chain}.values()]
assert not any(incl(t) for t in dead), "a rip would touch the processor cluster"
for t in dead: b.Remove(t)
print("ripped:", len(dead), "| J62-area pad stubs:", len(chain))
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[2], b); print("saved", sys.argv[2])
