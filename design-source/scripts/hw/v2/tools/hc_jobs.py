"""Write routing jobs (DRC-report format, for maze.py) for the high-current rails that are not drawn by the power blocks, and the
width table. KiCad Python: hc_jobs.py board.kicad_pcb jobs.json widths.json
Each net: its current terminals joined by a minimum spanning tree; pairs already joined by copper are skipped."""
import sys, re, json, math, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; b.BuildConnectivity(); conn = b.GetConnectivity()
import os
RAILS_ONLY = __name__ != "__main__"
RAILS = {   # net: (width mm, terminal selector)
    "+12V": (1.2, r"^(L1\.2|F7\.1)$"), "+12V_FAN": (1.2, r"^(F7\.2|J2[0-6]\.2)$"),
    "+5V": (1.2, r"^(L2\.2|F8\.1|F10\.1|F11\.1|F13\.1|F14\.1|D17\.2)$"), 
    "BRK_M": (2.0, r"^(R4[0-3]\.[12])$"), "BRK_R": (2.0, r"^(R4[23]\.2|Q8\.5)$")}
for i in range(1, 7): RAILS[f"FAN{i}_N"] = (1.2, r"^(Q9\d\.3|J2\d\.1|D\d+\.2)$")
jobs = []; widths = {}
def desc(p):
    n = p.GetNetname(); r = p.GetParentFootprint().GetReference()
    if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD: return f"Pad {p.GetNumber()} [{n}] of {r} on {'F.Cu' if p.IsOnLayer(pcbnew.F_Cu) else 'B.Cu'}"
    return f"PTH pad {p.GetNumber()} [{n}] of {r}"
for net, (w, sel) in RAILS.items():
    terms = [p for p in b.GetPads() if p.GetNetname() == net and re.match(sel, f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}")]
    zv = [v for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == net and "VIA" in sel
          and any(z.GetZoneName() == "cm5 5V pins" and z.Outline().Contains(v.GetPosition()) for z in b.Zones())]
    if zv: terms.append(max(zv, key=lambda v: v.GetPosition().x))   # one end point: the far end of the top-edge strip
    if len(terms) < 2: print("skip", net, len(terms)); continue
    widths[net] = w
    pos = lambda t: (MM(t.GetPosition().x), MM(t.GetPosition().y))
    done = {0}; edges = []
    while len(done) < len(terms):                                # Prim
        d, i, j = min((math.dist(pos(terms[i]), pos(terms[j])), i, j) for i in done for j in range(len(terms)) if j not in done)
        done.add(j); edges.append((i, j))
    for i, j in edges:
        a, c = terms[i], terms[j]
        if a.Type() == pcbnew.PCB_PAD_T and c.Type() == pcbnew.PCB_PAD_T and (c.GetParentFootprint().GetReference(), c.GetNumber()) in {(q.GetParentFootprint().GetReference(), q.GetNumber()) for q in conn.GetConnectedItems(a) if q.Type() == pcbnew.PCB_PAD_T}: continue
        it = lambda t: {"description": desc(t) if t.Type() == pcbnew.PCB_PAD_T else f"Via [{net}] on F.Cu - B.Cu", "pos": {"x": pos(t)[0], "y": pos(t)[1]}}
        jobs.append({"items": [it(a), it(c)]})
json.dump({"unconnected_items": jobs}, open(sys.argv[2], "w")); json.dump(widths, open(sys.argv[3], "w"))
print("jobs:", len(jobs), {n: sum(1 for j in jobs if f"[{n}]" in j["items"][0]["description"]) for n in widths})
