"""Find the groups of joined copper on power-plane nets that are named in the DRC open list and have no via or through-hole pad on
their plane, and write one job per group (start at a pad of the group, end on the plane) in the DRC-report format maze.py reads.
Run with KiCad's Python: iso.py board.kicad_pcb drc.json out.json"""
import sys, re, json, math, collections, pcbnew
board = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; PLANE = {"GND", "+3V3", "VMOT", "+24V"}
planes = collections.defaultdict(list)
for z in board.Zones():
    if z.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu) and "pour" not in z.GetZoneName() and not z.GetZoneName().startswith("hc "): planes[z.GetNetname()].append(z)
onplane = lambda net, x, y: any(z.Outline().Contains(pcbnew.VECTOR2I(int(x), int(y))) for z in planes[net])
listed = collections.defaultdict(list)                   # net -> [(x, y)] positions named in the open list
for u in json.load(open(sys.argv[2]))["unconnected_items"]:
    for it in u["items"]:
        m = re.search(r"\[([^\]]+)\]", it["description"])
        if m and m.group(1) in PLANE and not it["description"].startswith("Zone"): listed[m.group(1)].append((it["pos"]["x"] * 1e6, it["pos"]["y"] * 1e6))
out = []
for net in PLANE:
    items = [t for t in board.GetTracks() if t.GetNetname() == net]; pads = [p for p in board.GetPads() if p.GetNetname() == net]
    geo = []
    for t in items:
        if t.Type() == pcbnew.PCB_VIA_T: x, y = t.GetPosition().x, t.GetPosition().y; geo.append([None, x, y, x, y, t.GetBoundingBox().GetWidth() / 2])
        else: geo.append([t.GetLayer(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetWidth() / 2])
    n = len(geo) + len(pads); par = list(range(n))
    def find(a):
        while par[a] != a: par[a] = par[par[a]]; a = par[a]
        return a
    cell = collections.defaultdict(list)
    for i, g in enumerate(geo):
        k = max(1, int(math.hypot(g[3] - g[1], g[4] - g[2]) / 500000))
        for s in range(k + 1): cell[(int((g[1] + (g[3] - g[1]) * s / k) // 1000000), int((g[2] + (g[4] - g[2]) * s / k) // 1000000))].append(i)
    def near(g, x, y, tol=0):
        vx, vy = g[3] - g[1], g[4] - g[2]; L = vx * vx + vy * vy; u = 0 if L == 0 else max(0, min(1, ((x - g[1]) * vx + (y - g[2]) * vy) / L))
        return math.hypot(x - g[1] - u * vx, y - g[2] - u * vy) <= g[5] + tol
    def around(x, y):
        cx, cy = int(x // 1000000), int(y // 1000000)
        return {i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in cell.get((cx + dx, cy + dy), ())}
    for i, g in enumerate(geo):
        for x, y in ((g[1], g[2]), (g[3], g[4])):
            for j in around(x, y):
                h = geo[j]
                if j != i and (g[0] is None or h[0] is None or g[0] == h[0]) and near(h, x, y): par[find(i)] = find(j)
    for k, p in enumerate(pads):
        bb = p.GetBoundingBox(); smd = p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
        for i in around(p.GetPosition().x, p.GetPosition().y) | around(bb.GetLeft(), bb.GetTop()) | around(bb.GetRight(), bb.GetBottom()):
            g = geo[i]
            if (g[0] is None or not smd or p.IsOnLayer(g[0])) and any(p.HitTest(pcbnew.VECTOR2I(int(x), int(y))) for x, y in ((g[1], g[2]), (g[3], g[4]))): par[find(len(geo) + k)] = find(i)
    good = set(); named = set(); padof = {}
    for i, g in enumerate(geo):
        if g[0] is None and onplane(net, g[1], g[2]): good.add(find(i))
        if any(near(g, x, y, 20000) for x, y in listed[net]): named.add(find(i))
    for k, p in enumerate(pads):
        r = find(len(geo) + k)
        if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD and onplane(net, p.GetPosition().x, p.GetPosition().y): good.add(r)
        elif p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD: padof.setdefault(r, p)
        if any(p.HitTest(pcbnew.VECTOR2I(int(x), int(y))) for x, y in listed[net]): named.add(r)
    for r in named - good:
        p = padof.get(r)
        if p is None: continue
        lay = "F.Cu" if p.IsOnLayer(pcbnew.F_Cu) else "B.Cu"; pos = {"x": MM(p.GetPosition().x), "y": MM(p.GetPosition().y)}
        out.append({"items": [{"description": f"Pad {p.GetNumber()} [{net}] of {p.GetParentFootprint().GetReference()} on {lay}", "pos": pos},
                              {"description": f"Zone 'plane' [{net}] on In1.Cu", "pos": pos}]})
json.dump({"unconnected_items": out}, open(sys.argv[3], "w"))
print("cut-off groups:", collections.Counter(re.search(r"\[([^\]]+)\]", o["items"][0]["description"]).group(1) for o in out), [o["items"][0]["description"][4:22] for o in out][:40])
