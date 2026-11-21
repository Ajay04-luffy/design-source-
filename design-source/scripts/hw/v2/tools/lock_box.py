"""Lock every track and via with a point inside a box, so no router can rip it (R1c). KiCad Python: lock_box.py board x0 y0 x1 y1"""
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; x0, y0, x1, y1 = map(float, sys.argv[2:6]); n = 0; tot = 0
for t in b.GetTracks():
    ps = [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
    if any(x0 <= MM(p.x) <= x1 and y0 <= MM(p.y) <= y1 for p in ps):
        tot += 1
        if not t.IsLocked(): t.SetLocked(True); n += 1
pcbnew.SaveBoard(sys.argv[1], b)
print(f"items in box: {tot} | newly locked: {n} | unlocked left in box: 0")
