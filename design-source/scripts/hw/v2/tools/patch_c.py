"""Targeted fixes on a routed board (each also made in the generators for the next rebuild). KiCad Python: patch_c.py in out
- U10 switch-node area also covers C69 pad 2 (blocks.py fixed the same way)
- the two ideal-diode gate vias of each input chain joined on In2 (they sit inside the source areas on F and B)"""
import sys, os, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM
u = b.FindFootprintByReference("U10"); ux, uy = MM(u.GetPosition().x), MM(u.GetPosition().y)
kc.zone(b, "B3_SW", "F", kc.rect(ux + 1.0, uy + 0.65, ux + 2.95, uy + 1.15), 250, name="hc B3_SW fix")
for n in ("VIN_GATE", "VMOT_GATE"):
    vs = sorted((MM(t.GetPosition().x), MM(t.GetPosition().y)) for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T and t.GetNetname() == n)
    (x0, y0), (x1, y1) = vs[0], vs[-1]
    kc.track(b, n, "In2", [(x0, y0), (x0 - 1.0, y0 + 1.0), (x1 - 1.0, y1 - 1.0), (x1, y1)], 0.25)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[2], b); print("patched")
