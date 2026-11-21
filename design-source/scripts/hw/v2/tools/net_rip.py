"""Remove every track and via of the nets matching a regex (pads stay), outside the protected areas. KiCad Python: net_rip.py board REGEX [keep=x0,y0,x1,y1]
Used to re-route a supply path from scratch at its current width (R2 pre-step). Edits in place."""
import sys, re, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; rx = re.compile(sys.argv[2])
KEEP = [tuple(map(float, a[5:].split(","))) for a in sys.argv[3:] if a.startswith("keep=")]   # e.g. the fine-pitch socket escapes:
#   kept only when the item lies wholly inside (an item that leaves the box is part of the path being rebuilt)
PROT = [(177.4, 108.4, 214.6, 145.6), (0, 153.0, 338.5, 220.5), (7.0, 7.0, 94.5, 50.83), (7.0, 111.0, 111.5, 149.9), (95.6, 0.17, 140.7, 46.5)]
dead = []
for t in b.GetTracks():
    if not rx.search(t.GetNetname()): continue
    ps = [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
    if any(r[0] <= MM(p.x) <= r[2] and r[1] <= MM(p.y) <= r[3] for p in ps for r in PROT): continue
    if any(all(r[0] <= MM(p.x) <= r[2] and r[1] <= MM(p.y) <= r[3] for p in ps) for r in KEEP): continue
    dead.append(t)
for t in dead: b.Remove(t)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b); print("removed", len(dead), "items of", sys.argv[2])
