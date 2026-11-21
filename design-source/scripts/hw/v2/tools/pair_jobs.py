"""Jobs (maze.py format) for the fast pairs: per net a minimum spanning tree over its pads, skipping pads already joined.
KiCad Python: pair_jobs.py board.kicad_pcb jobs.json widths.json"""
import sys, re, json, math, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; b.BuildConnectivity(); c = b.GetConnectivity()
PAIRS = re.compile(r"^(CAM_D\d|DSI_D\d|DSI_C|HDMI_D\d|HDMI_CK)[PN]$|^(CM5_OTG|CM5_USB|HUB1|USBA\d|USBC|USBX|USB_MCU)_D[PM]$|^CAN[HL]$")
d = lambda p: (f"Pad {p.GetNumber()} [{p.GetNetname()}] of {p.GetParentFootprint().GetReference()} on {'F.Cu' if p.IsOnLayer(pcbnew.F_Cu) else 'B.Cu'}"
               if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD else f"PTH pad {p.GetNumber()} [{p.GetNetname()}] of {p.GetParentFootprint().GetReference()}")
pos = lambda p: (MM(p.GetPosition().x), MM(p.GetPosition().y))
by = {}
for p in b.GetPads():
    if PAIRS.match(p.GetNetname()): by.setdefault(p.GetNetname(), []).append(p)
vias = {}
for v in b.GetTracks():
    if v.Type() == pcbnew.PCB_VIA_T and PAIRS.match(v.GetNetname()): vias.setdefault(v.GetNetname(), []).append(v)
def end(p):
    """a fine-pitch pad that already has its escape via: start from the via (the pad itself is boxed in by its neighbours)"""
    near = [v for v in vias.get(p.GetNetname(), []) if math.dist(pos(v), pos(p)) < 2.0]
    if near and p.GetParentFootprint().GetReference()[0] in "JU":
        v = min(near, key=lambda v: math.dist(pos(v), pos(p))); return {"description": f"Via [{p.GetNetname()}] on F.Cu - B.Cu", "pos": dict(zip("xy", pos(v)))}
    return {"description": d(p), "pos": dict(zip("xy", pos(p)))}
jobs = []; widths = {}
for n, ps in sorted(by.items()):
    widths[n] = 0.15; done = {0}
    while len(done) < len(ps):
        _, i, j = min((math.dist(pos(ps[i]), pos(ps[j])), i, j) for i in done for j in range(len(ps)) if j not in done)
        done.add(j)
        if (ps[j].GetParentFootprint().GetReference(), ps[j].GetNumber()) in {(q.GetParentFootprint().GetReference(), q.GetNumber()) for q in c.GetConnectedItems(ps[i]) if q.Type() == pcbnew.PCB_PAD_T}: continue
        jobs.append({"items": [end(ps[i]), end(ps[j])]})
json.dump({"unconnected_items": jobs}, open(sys.argv[2], "w")); json.dump(widths, open(sys.argv[3], "w")); print("pair jobs:", len(jobs), "nets", len(by))
