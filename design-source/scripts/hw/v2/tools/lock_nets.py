"""Lock all tracks/vias of nets matching a regex (so later router runs keep them). KiCad Python: lock_nets.py board REGEX"""
import sys, re, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); r = re.compile(sys.argv[2]); n = 0
for t in b.GetTracks():
    if r.search(t.GetNetname()) and not t.IsLocked(): t.SetLocked(True); n += 1
pcbnew.SaveBoard(sys.argv[1], b); print("locked", n)
