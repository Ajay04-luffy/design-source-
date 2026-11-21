"""Small pcbnew helpers shared by the v2 layout scripts (run with KiCad's Python). All coordinates in mm, board coordinates."""
import json, os, pcbnew
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # .../hw
KFP = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"
mm, MM = pcbnew.FromMM, pcbnew.ToMM
V = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))
PARTS = {p["ref"]: p for p in json.load(open(f"{ROOT}/mainboard/partlist.json")) if p["fp"]}
L = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu, "In1": pcbnew.In1_Cu, "In2": pcbnew.In2_Cu, "In3": pcbnew.In3_Cu, "In4": pcbnew.In4_Cu,
     "In5": pcbnew.In5_Cu, "In6": pcbnew.In6_Cu}

def new_board(nets):
    b = pcbnew.BOARD(); b.SetCopperLayerCount(8); b.GetDesignSettings().SetBoardThickness(mm(1.6))
    for n in sorted(nets): b.Add(pcbnew.NETINFO_ITEM(b, n))
    for l in (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu): b.SetLayerType(l, pcbnew.LT_POWER)
    return b
def net(b, n):
    ni = b.FindNet(n)
    if ni is None: ni = pcbnew.NETINFO_ITEM(b, n); b.Add(ni)
    return ni
def outline(b, x0, y0, x1, y1):
    for a, c in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(V(*a)); s.SetEnd(V(*c)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)
def place(b, ref, x, y, rot, side="F"):
    """Load the part's footprint, place it (pad positions on the back equal the front-side rotation, see LESSONS), assign nets."""
    p = PARTS[ref]; lib, name = p["fp"].split(":")
    fp = pcbnew.FootprintLoad(f"{ROOT}/mainboard/mainboard.pretty" if lib == "mainboard" else f"{KFP}/{lib}.pretty", name)
    fp.SetReference(ref); fp.SetValue(p["value"]); fp.SetFPID(pcbnew.LIB_ID(lib, name)); b.Add(fp)
    fp.SetPosition(V(x, y))
    if side == "B": fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    fp.SetOrientationDegrees(rot)
    for k, v in (("LCSC", p["lcsc"]), ("MPN", p["mpn"])):
        if v:
            fp.SetField(k, v)
    for t in fp.GetFields():
        if t.GetName() in ("LCSC", "MPN"): t.SetVisible(False)                  # data fields, not silkscreen
    if "BUZ-TH_BD12.0" in name:                        # replace the library's line "courtyard" (self-intersecting) by the 12 mm body circle + 0.3 mm
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd): fp.Remove(g)
        c = pcbnew.PCB_SHAPE(fp); c.SetShape(pcbnew.SHAPE_T_CIRCLE); c.SetCenter(fp.GetPosition()); c.SetEnd(fp.GetPosition() + pcbnew.VECTOR2I(mm(6.3), 0))
        c.SetLayer(pcbnew.F_CrtYd); c.SetWidth(mm(0.05)); fp.Add(c)
    if side == "B":                                    # back-side text reads correctly from below
        for t in list(fp.GetFields()) + [g for g in fp.GraphicalItems() if isinstance(g, pcbnew.PCB_TEXT)]: t.SetMirrored(True)
    for pad in fp.Pads():
        n = p["pins"].get(pad.GetNumber())
        if n: pad.SetNet(net(b, n))
        if pad.GetNumber() and pad.GetLocalZoneConnection() == pcbnew.ZONE_CONNECTION_NONE:
            pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)       # library tab pads (SO-8FL) say "no zone"; the tab is the current path
    return fp
def padxy(fp, num):
    p = next(q for q in fp.Pads() if q.GetNumber() == num); return MM(p.GetPosition().x), MM(p.GetPosition().y)
def track(b, n, layer, pts, w):
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(b); t.SetStart(V(x0, y0)); t.SetEnd(V(x1, y1)); t.SetWidth(mm(w)); t.SetLayer(L[layer]); t.SetNet(net(b, n))
        t.SetLocked(True); b.Add(t); out.append(t)
    return out
def via(b, n, x, y, d=0.6, drill=0.3):
    v = pcbnew.PCB_VIA(b); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetPosition(V(x, y)); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    try: v.SetWidth(pcbnew.F_Cu, mm(d))
    except TypeError: v.SetWidth(mm(d))
    v.SetDrill(mm(drill)); v.SetNet(net(b, n)); v.SetLocked(True); b.Add(v); return v
def zone(b, n, layer, pts, prio=10, name=None, clr=0.2, full=True, minw=0.25):
    z = pcbnew.ZONE(b); z.SetLayer(L[layer]); z.SetNet(net(b, n)); z.SetZoneName(name or f"hc {n}")
    o = z.Outline(); o.NewOutline()
    for x, y in pts: o.Append(mm(x), mm(y))
    z.SetAssignedPriority(prio); z.SetMinThickness(mm(minw)); z.SetLocalClearance(mm(clr))
    if full: z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    else: z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.4))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); z.SetLocked(True); b.Add(z); return z
rect = lambda x0, y0, x1, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
def no_pour(b, x, y, r=1.0, name="kelvin"):
    """Rule area (all copper layers) where no zone may fill: a ground via inside it joins only its tracks, not the planes (Kelvin)."""
    z = pcbnew.ZONE(b); z.SetIsRuleArea(True); z.SetLayerSet(pcbnew.LSET.AllCuMask(8)); z.SetZoneName(name)
    z.SetDoNotAllowZoneFills(True); z.SetDoNotAllowVias(False); z.SetDoNotAllowTracks(False); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    o = z.Outline(); o.NewOutline()
    for k in range(16):
        import math; o.Append(mm(x + r * math.cos(k * math.pi / 8)), mm(y + r * math.sin(k * math.pi / 8)))
    b.Add(z); return z
