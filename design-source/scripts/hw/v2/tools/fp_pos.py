"""Footprint positions of a board as JSON lines (to compare two boards: 'no footprint moved'). KiCad Python: fp_pos.py board.kicad_pcb"""
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM
for f in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
    print(f.GetReference(), round(MM(f.GetPosition().x), 4), round(MM(f.GetPosition().y), 4), round(f.GetOrientationDegrees(), 2), int(f.IsFlipped()))
