"""Supply nets split into pieces (sibling of iso2.py, R1b). KiCad Python: supply_check.py board.kicad_pcb [jobs.json]
For every supply net (GND, every '+' net, VMOT/VIN chain, *_3V3, *_5V, HDMI_5V*, VBUS, V3IN, VDDA, CM5_VBAT, driver M*_5V/VCC/VG):
the pads are grouped by copper connection (tracks, vias, zones); a net is whole when it forms one group. A plane net (GND, +3V3, +24V,
VMOT) also counts as whole when every group reaches its plane zone (In1 / In4 / In6), which is the iso2.py test.
Prints one line per supply net that is not whole, and the total. jobs.json: one maze.py job per missing link (nearest pads of two groups)."""
import sys, re, json, math, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; b.BuildConnectivity(); c = b.GetConnectivity()
SUP = re.compile(r"^(GND|\+.*|VMOT|VMOT_(F|P|S|RAW)|VIN_(F|P|S|RAW)|.*_3V3|.*_5V|HDMI_5V.*|USBA\d_VBUS|VBUS_C|V3IN|VDDA|CM5_VBAT|M\d+_(5V|VCC|VG))$")
PL = {"GND", "+3V3", "+24V", "VMOT"}; PLY = (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu)
pads = collections.defaultdict(list)
for p in b.GetPads():
    if p.GetNetname() and SUP.match(p.GetNetname()): pads[p.GetNetname()].append(p)
bad = {}; jobs = []; nets = 0; vias_of = {}
for v in b.GetTracks():
    if v.Type() == pcbnew.PCB_VIA_T: vias_of.setdefault(v.GetNetname(), []).append(v)
for net, ps in sorted(pads.items()):
    nets += 1; seen = {}; groups = []
    for p in ps:
        u = p.m_Uuid.AsString()
        if u in seen: continue
        items = list(c.GetConnectedItems(p)); g = [p]; seen[u] = 1
        on_plane = any(i.Type() == pcbnew.PCB_ZONE_T and i.GetLayer() in PLY for i in items)
        for i in items:
            if i.Type() == pcbnew.PCB_PAD_T and i.m_Uuid.AsString() not in seen: seen[i.m_Uuid.AsString()] = 1; g.append(i)
        groups.append((g, on_plane))
    broken = [g for g, on in groups if not on] if net in PL else ([g for g, _ in groups] if len(groups) > 1 else [])
    if not broken: continue
    n_missing = len(broken) if net in PL else len(groups) - 1
    bad[net] = (n_missing, [f"{g[0].GetParentFootprint().GetReference()}.{g[0].GetNumber()}" for g in (broken if net in PL else [g for g, _ in groups])][:12])
    if net not in PL:                                              # jobs: shortest links that join all groups (Kruskal over groups)
        G = [g for g, _ in groups]; par = list(range(len(G)))
        def f(i):
            while par[i] != i: i = par[i]
            return i
        cand = sorted((min(((a, z) for a in G[i] for z in G[j]), key=lambda q: (q[0].GetPosition() - q[1].GetPosition()).EuclideanNorm()), i, j)
                      for i in range(len(G)) for j in range(i + 1, len(G)))
        cand.sort(key=lambda e: (e[0][0].GetPosition() - e[0][1].GetPosition()).EuclideanNorm())
        d = lambda p: (f"Pad {p.GetNumber()} [{net}] of {p.GetParentFootprint().GetReference()} on {'F.Cu' if p.IsOnLayer(pcbnew.F_Cu) else 'B.Cu'}" if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD
                       else f"PTH pad {p.GetNumber()} [{net}] of {p.GetParentFootprint().GetReference()}")
        def end(p):                                                # a 0.4 mm-pitch socket pin starts at its own escape via (<= 3 mm), not at the pin
            if p.GetParentFootprint().GetReference() in ("J57", "J58"):
                vs = [v for v in vias_of.get(net, []) if (v.GetPosition() - p.GetPosition()).EuclideanNorm() < pcbnew.FromMM(3.0)
                      and any(i.Type() == pcbnew.PCB_PAD_T and i.m_Uuid.AsString() == p.m_Uuid.AsString() for i in c.GetConnectedItems(v))]
                if vs:
                    v = min(vs, key=lambda v: (v.GetPosition() - p.GetPosition()).EuclideanNorm())
                    return {"description": f"Via [{net}] on F.Cu - B.Cu", "pos": {"x": MM(v.GetPosition().x), "y": MM(v.GetPosition().y)}}
            return {"description": d(p), "pos": {"x": MM(p.GetPosition().x), "y": MM(p.GetPosition().y)}}
        for (a, z), i, j in cand:
            if f(i) == f(j): continue
            par[f(i)] = f(j)
            jobs.append({"items": [end(a), end(z)]})
for net, (n, refs) in bad.items(): print(f"  {net}: {n} piece(s) not joined | groups start at {refs}")
print(f"supply nets checked: {nets} | nets not whole: {len(bad)} | missing links: {sum(v[0] for v in bad.values())}")
if len(sys.argv) > 2: json.dump({"unconnected_items": jobs}, open(sys.argv[2], "w")); print("jobs written:", len(jobs))
