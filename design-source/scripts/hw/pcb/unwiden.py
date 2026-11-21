"""After hc_widen.py: put every track named in a DRC clearance/short error back to the width it has in the reference board.
Run with KiCad's Python: unwiden.py board.kicad_pcb reference.kicad_pcb drc.json"""
import sys, re, json, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); ref = pcbnew.LoadBoard(sys.argv[2]); MM = pcbnew.ToMM
key = lambda t: (t.GetNetname(), t.GetLayer(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y)
orig = {key(t): t.GetWidth() for t in ref.GetTracks() if t.Type() != pcbnew.PCB_VIA_T}
bad = set()
for v in json.load(open(sys.argv[3]))["violations"]:
    if v["type"] in ("clearance", "shorting_items"):
        for i in v["items"]:
            m = re.match(r"Track \[([^\]]+)\] on (\S+), length ([\d.]+)", i["description"])
            if m: bad.add((m.group(1), m.group(2), round(float(m.group(3)), 3)))
n = 0
for t in b.GetTracks():
    if t.Type() != pcbnew.PCB_VIA_T and (t.GetNetname(), b.GetLayerName(t.GetLayer()), round(MM(t.GetLength()), 3)) in bad and key(t) in orig and orig[key(t)] < t.GetWidth():
        t.SetWidth(orig[key(t)]); n += 1
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b); print("tracks put back:", n)
