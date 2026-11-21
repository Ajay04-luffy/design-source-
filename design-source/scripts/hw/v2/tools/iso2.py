"""Cut-off power groups, full count (no DRC list cap). KiCad Python: iso2.py board.kicad_pcb [jobs.json]
A group = the copper connected to a GND/+3V3/+24V/VMOT pad. It is cut off when it touches no plane zone (In1/In4/In6) of its net.
With jobs.json: one maze.py job per cut-off group (its pad -> the nearest via of the same net that is on the plane)."""
import sys, json, math, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; b.BuildConnectivity(); c = b.GetConnectivity()
PL = {"GND", "+3V3", "+24V", "VMOT"}; PLY = (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu)
seen = set(); cut = []; onv = collections.defaultdict(list)
for v in b.GetTracks():
    if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() in PL and any(i.Type() == pcbnew.PCB_ZONE_T and i.GetLayer() in PLY for i in c.GetConnectedItems(v)):
        onv[v.GetNetname()].append((MM(v.GetPosition().x), MM(v.GetPosition().y)))
for p in b.GetPads():
    n = p.GetNetname()
    if n not in PL or p.m_Uuid.AsString() in seen: continue
    items = list(c.GetConnectedItems(p))
    for i in items:
        if i.Type() == pcbnew.PCB_PAD_T: seen.add(i.m_Uuid.AsString())
    if not any(i.Type() == pcbnew.PCB_ZONE_T and i.GetLayer() in PLY for i in items): cut.append(p)
by = collections.Counter(p.GetNetname() for p in cut)
print("cut-off power groups:", len(cut), dict(by), [f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}" for p in cut][:60])
if len(sys.argv) > 2:
    jobs = []
    for p in cut:
        n = p.GetNetname(); x, y = MM(p.GetPosition().x), MM(p.GetPosition().y)
        if not onv[n]: continue
        vx, vy = min(onv[n], key=lambda q: math.dist(q, (x, y)))
        lay = "F.Cu" if p.IsOnLayer(pcbnew.F_Cu) else "B.Cu"
        d = f"Pad {p.GetNumber()} [{n}] of {p.GetParentFootprint().GetReference()} on {lay}" if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD else f"PTH pad {p.GetNumber()} [{n}] of {p.GetParentFootprint().GetReference()}"
        jobs.append({"items": [{"description": d, "pos": {"x": x, "y": y}}, {"description": f"Via [{n}] on F.Cu - B.Cu", "pos": {"x": vx, "y": vy}}]})
    json.dump({"unconnected_items": jobs}, open(sys.argv[2], "w")); print("jobs written:", len(jobs))
