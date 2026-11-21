"""Jobs (maze.py format) joining given pins to the nearest other pad of their net (local escape on any layer).
KiCad Python: pin_jobs.py board.kicad_pcb out.json REF.PIN,REF.PIN,..."""
import sys, json, math, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; jobs = []
d = lambda p: (f"Pad {p.GetNumber()} [{p.GetNetname()}] of {p.GetParentFootprint().GetReference()} on {'F.Cu' if p.IsOnLayer(pcbnew.F_Cu) else 'B.Cu'}"
               if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD else f"PTH pad {p.GetNumber()} [{p.GetNetname()}] of {p.GetParentFootprint().GetReference()}")
pos = lambda p: (MM(p.GetPosition().x), MM(p.GetPosition().y))
for rp in sys.argv[3].split(","):
    r, n = rp.split("."); p = next(q for q in b.FindFootprintByReference(r).Pads() if q.GetNumber() == n)
    o = min((q for q in b.GetPads() if q.GetNetname() == p.GetNetname() and q.GetParentFootprint().GetReference() != r), key=lambda q: math.dist(pos(p), pos(q)))
    jobs.append({"items": [{"description": d(p), "pos": dict(zip("xy", pos(p)))}, {"description": d(o), "pos": dict(zip("xy", pos(o)))}]})
json.dump({"unconnected_items": jobs}, open(sys.argv[2], "w")); print("pin jobs:", len(jobs))
