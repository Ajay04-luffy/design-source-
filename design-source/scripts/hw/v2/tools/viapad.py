"""Count vias whose centre lies inside an SMD pad (same test as check_all.sh). KiCad Python: viapad.py board.kicad_pcb"""
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); n = 0
smd = [p for p in b.GetPads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
for v in b.GetTracks():
    if v.Type() == pcbnew.PCB_VIA_T and any(p.HitTest(v.GetPosition()) for p in smd): n += 1
print("vias inside SMD pads:", n)
