"""ASCII map of part courtyards (F = upper case side letter, B = lower) and other-net F/B copper areas on a 1 mm grid.
KiCad Python: freemap.py board.kicad_pcb x0 y0 x1 y1.  '.' free both sides, 'F' front taken, 'b' back taken, '#' both, 'z' copper area"""
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); M = pcbnew.ToMM; x0, y0, x1, y1 = map(int, sys.argv[2:6])
W, H = x1 - x0, y1 - y0; g = [[0] * W for _ in range(H)]
def mark(bb, bit):
    for j in range(max(0, int(M(bb.GetY())) - y0), min(H, int(M(bb.GetBottom())) - y0 + 1)):
        for i in range(max(0, int(M(bb.GetX())) - x0), min(W, int(M(bb.GetRight())) - x0 + 1)): g[j][i] |= bit
for f in b.GetFootprints():
    bb = f.GetCourtyard(pcbnew.B_Cu if f.IsFlipped() else pcbnew.F_Cu).BBox()
    if bb.GetWidth() == 0: bb = f.GetBoundingBox(False)
    mark(bb, 2 if f.IsFlipped() else 1)
for z in b.Zones():
    if not z.GetIsRuleArea() and z.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu): mark(z.GetBoundingBox(), 4)
ch = {0: ".", 1: "F", 2: "b", 3: "#"}
print("     " + "".join(str((x0 + i) // 10 % 10) if (x0 + i) % 10 == 0 else " " for i in range(W)))
for j in range(H): print(f"{y0 + j:4d} " + "".join("z" if v & 4 else ch[v & 3] for v in g[j]))
