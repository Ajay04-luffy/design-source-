"""Copper length per net and layer inside a box (R7: how much of the current paths still runs on F / B). KiCad Python:
    layer_len.py board.kicad_pcb REGEX [x0 y0 x1 y1]       (default box: the corner x 262-338.5, y 0-121); prints mm per layer and the
longest single F / B segment run per net"""
import sys, re, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; rx = re.compile(sys.argv[2])
X0, Y0, X1, Y1 = map(float, sys.argv[3:7]) if len(sys.argv) > 6 else (262.0, 0.0, 338.5, 121.0)
L = collections.defaultdict(lambda: collections.defaultdict(float)); vias = collections.Counter()
for t in b.GetTracks():
    n = t.GetNetname()
    if not rx.search(n): continue
    ps = [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
    if not any(X0 <= MM(p.x) <= X1 and Y0 <= MM(p.y) <= Y1 for p in ps): continue
    if t.Type() == pcbnew.PCB_VIA_T: vias[n] += 1
    else: L[n][b.GetLayerName(t.GetLayer())] += MM(t.GetLength())
for n in sorted(L): print(f"{n:12} vias {vias[n]:3} |", " ".join(f"{k} {v:.1f}" for k, v in sorted(L[n].items())))
