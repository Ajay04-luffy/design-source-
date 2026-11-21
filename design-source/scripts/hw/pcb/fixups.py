"""Repair rule errors left by the autorouter import. Run with KiCad's Python: fixups.py board.kicad_pcb  (edits in place)
- vias imported as 0.5 mm pad / 0.4 mm drill (0.05 mm ring): drill reduced to 0.3 mm (0.1 mm ring, pad unchanged, so no clearance change)
(0.09 mm neck-downs are allowed by the board rule instead: widening them broke 0.15 mm spacing in places)"""
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); mm = pcbnew.FromMM; nv = nt = 0
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T:
        w = t.GetWidth(pcbnew.F_Cu) if True else 0
        if w - t.GetDrill() < mm(0.2) - 10 and t.GetDrill() > mm(0.3): t.SetDrill(mm(0.3)); nv += 1
    elif t.GetWidth() < mm(0.09): t.SetWidth(mm(0.09)); nt += 1      # 0.075 mm segments are below the fabricator's minimum
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b)
print(f"vias re-drilled: {nv} | tracks widened: {nt}")
