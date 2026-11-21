"""Compare the copper (tracks and vias) of some nets between two boards.
    KiCad Python: net_diff.py a.kicad_pcb b.kicad_pcb NET [NET...]
                  net_diff.py a.kicad_pcb b.kicad_pcb box=x0,y0,x1,y1    (every track / via of any net with a point in the box)
Each board is read in its own process (a second LoadBoard in one process returns raw SWIG objects, LESSONS 45)."""
import sys, json, subprocess
DUMP = r'''
import sys, json, pcbnew
MM = pcbnew.ToMM; b = pcbnew.LoadBoard(sys.argv[1]); nets = set(sys.argv[2:]); out = {n: [] for n in nets}
BOX = [tuple(map(float, a[4:].split(","))) for a in nets if a.startswith("box=")]
for t in b.GetTracks():
    n = t.GetNetname()
    if BOX:
        x0, y0, x1, y1 = BOX[0]; ps = [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
        if not any(x0 <= MM(p.x) <= x1 and y0 <= MM(p.y) <= y1 for p in ps): continue
        key = next(iter(nets))
        if t.Type() == pcbnew.PCB_VIA_T: out[key].append(["via", n, round(MM(t.GetPosition().x), 3), round(MM(t.GetPosition().y), 3), round(MM(t.GetWidth(pcbnew.F_Cu)), 3)])
        else:
            e = sorted([(round(MM(t.GetStart().x), 3), round(MM(t.GetStart().y), 3)), (round(MM(t.GetEnd().x), 3), round(MM(t.GetEnd().y), 3))])
            out[key].append([b.GetLayerName(t.GetLayer()), n, *e[0], *e[1], round(MM(t.GetWidth()), 3)])
        continue
    if n not in nets: continue
    if t.Type() == pcbnew.PCB_VIA_T: out[n].append(["via", round(MM(t.GetPosition().x), 3), round(MM(t.GetPosition().y), 3), round(MM(t.GetWidth(pcbnew.F_Cu)), 3)])
    else:
        e = sorted([(round(MM(t.GetStart().x), 3), round(MM(t.GetStart().y), 3)), (round(MM(t.GetEnd().x), 3), round(MM(t.GetEnd().y), 3))])
        out[n].append([b.GetLayerName(t.GetLayer()), *e[0], *e[1], round(MM(t.GetWidth()), 3)])
print("JSON" + json.dumps(out))
'''
def dump(path):
    r = subprocess.run([sys.executable, "-c", DUMP, path] + sys.argv[3:], capture_output=True, text=True)
    return json.loads(next(l for l in r.stdout.splitlines() if l.startswith("JSON"))[4:])
A, B = dump(sys.argv[1]), dump(sys.argv[2])
for net in sys.argv[3:]:
    a, c = {tuple(x) for x in A[net]}, {tuple(x) for x in B[net]}
    if len(a - c) or len(c - a): print("   only in first (sample):", sorted(a - c)[:6], "\n   only in second (sample):", sorted(c - a)[:6])
    print(f"{net}: {len(a)} items in first, {len(c)} in second | only in first {len(a - c)} | only in second {len(c - a)} | {'IDENTICAL' if a == c else 'DIFFERENT'}")
