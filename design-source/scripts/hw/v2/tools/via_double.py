"""Second via at each layer change of a current path (R7, USB-A VBUS). KiCad Python: via_double.py board.kicad_pcb REGEX
For every via of a matching net that joins exactly two copper layers (its tracks), a second 0.5 / 0.3 mm via is placed 0.8-1.4 mm away
where it keeps 0.2 mm to every other-net item on every layer, and joined to the first by a short track on both layers at the width of
the tracks there. Prints placed / no room. Edits in place."""
import sys, re, math, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM, mm = pcbnew.ToMM, pcbnew.FromMM; rx = re.compile(sys.argv[2])
items = list(b.GetTracks()); pads = list(b.GetPads()); placed = nor = 0; new = []
def clear(x, y, r, net):
    P = pcbnew.VECTOR2I(mm(x), mm(y))
    for t in items + new:
        if t.GetNetname() == net: continue
        if t.Type() == pcbnew.PCB_VIA_T:
            if (t.GetPosition() - P).EuclideanNorm() < mm(r + 0.2 + MM(t.GetWidth(pcbnew.F_Cu)) / 2): return False
        elif t.HitTest(P, mm(r + 0.2)): return False
    for p in pads:
        if p.GetNetname() != net and p.HitTest(P, mm(r + 0.2)): return False
    bb = b.GetBoardEdgesBoundingBox()
    return MM(bb.GetLeft()) + 1 < x < MM(bb.GetRight()) - 1 and MM(bb.GetTop()) + 1 < y < MM(bb.GetBottom()) - 1
for v in [t for t in items if t.Type() == pcbnew.PCB_VIA_T and rx.search(t.GetNetname())]:
    n = v.GetNetname(); vx, vy = MM(v.GetPosition().x), MM(v.GetPosition().y)
    tr = [t for t in items if t.Type() != pcbnew.PCB_VIA_T and t.GetNetname() == n and (t.GetStart() == v.GetPosition() or t.GetEnd() == v.GetPosition())]
    lays = {}
    for t in tr: lays[t.GetLayer()] = max(lays.get(t.GetLayer(), 0), MM(t.GetWidth()))
    if len(lays) != 2: continue
    spot = None
    for d in (0.8, 1.0, 1.2, 1.4):
        for k in range(16):
            x, y = vx + d * math.cos(k * math.pi / 8), vy + d * math.sin(k * math.pi / 8)
            if clear(x, y, 0.25, n) and all(clear(vx + (x - vx) * i / 6, vy + (y - vy) * i / 6, w / 2, n) for w in lays.values() for i in range(7)): spot = (x, y); break
        if spot: break
    if not spot: nor += 1; print("  no room at", round(vx, 2), round(vy, 2), n); continue
    u = pcbnew.PCB_VIA(b); u.SetViaType(pcbnew.VIATYPE_THROUGH); u.SetPosition(pcbnew.VECTOR2I(mm(spot[0]), mm(spot[1]))); u.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    u.SetWidth(pcbnew.F_Cu, mm(0.5)); u.SetDrill(mm(0.3)); u.SetNet(v.GetNet()); b.Add(u); new.append(u)
    for L, w in lays.items():
        t = pcbnew.PCB_TRACK(b); t.SetStart(v.GetPosition()); t.SetEnd(u.GetPosition()); t.SetWidth(mm(w)); t.SetLayer(L); t.SetNet(v.GetNet()); b.Add(t); new.append(t)
    placed += 1
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b); print("second vias placed:", placed, "| no room:", nor)
