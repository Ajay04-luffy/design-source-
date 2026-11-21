"""Tie an open GND pin of a QFP/QFN straight to the chip's own exposed pad (same net, same footprint) with a short top-layer track.
Run with KiCad's Python: ep_tie.py board.kicad_pcb REF.PIN [REF.PIN ...]   (edits in place; check with DRC afterwards)"""
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; mm = pcbnew.FromMM
for rp in sys.argv[2:]:
    ref, pin = rp.split("."); fp = b.FindFootprintByReference(ref); pad = next(p for p in fp.Pads() if p.GetNumber() == pin)
    eps = [p for p in fp.Pads() if p.GetNetname() == pad.GetNetname() and p is not pad and p.IsOnLayer(pcbnew.F_Cu) and p.GetBoundingBox().GetWidth() > mm(2)]
    if not eps: print(rp, "no exposed pad of the same net"); continue
    e = max(eps, key=lambda p: p.GetBoundingBox().GetWidth()).GetBoundingBox(); c = pad.GetPosition()
    x = min(max(c.x, e.GetLeft() + mm(0.3)), e.GetRight() - mm(0.3)); y = min(max(c.y, e.GetTop() + mm(0.3)), e.GetBottom() - mm(0.3))
    # a neighbour's fan-out via in the way is pushed sideways just far enough (its track ends follow)
    import math
    for v in [v for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() != pad.GetNetname()]:
        p = v.GetPosition(); vx, vy = x - c.x, y - c.y; L = vx * vx + vy * vy; u = max(0, min(1, ((p.x - c.x) * vx + (p.y - c.y) * vy) / L))
        dx, dy = p.x - c.x - u * vx, p.y - c.y - u * vy; dd = math.hypot(dx, dy); need = v.GetBoundingBox().GetWidth() / 2 + mm(0.15 + 0.075 + 0.012)
        if 0 < dd < need:
            q = pcbnew.VECTOR2I(int(p.x + dx / dd * (need - dd)), int(p.y + dy / dd * (need - dd)))
            for tr in b.GetTracks():
                if tr.Type() != pcbnew.PCB_VIA_T and tr.GetNetname() == v.GetNetname():
                    if tr.GetStart() == p: tr.SetStart(q)
                    if tr.GetEnd() == p: tr.SetEnd(q)
            v.SetPosition(q); print("  via", v.GetNetname(), "moved", round(MM(need - dd), 2), "mm")
    t = pcbnew.PCB_TRACK(b); t.SetStart(c); t.SetEnd(pcbnew.VECTOR2I(x, y)); t.SetWidth(mm(0.15)); t.SetLayer(pcbnew.F_Cu); t.SetNet(pad.GetNet()); b.Add(t)
    print(rp, "tied to exposed pad, length", round(MM(t.GetLength()), 2))
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b)
