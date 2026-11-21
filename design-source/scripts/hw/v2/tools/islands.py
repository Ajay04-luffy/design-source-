"""Remove floating copper of supply nets: tracks / vias of a net that reach no pad and no zone (left by rips and by the rail).
KiCad Python: islands.py board.kicad_pcb [x0 y0 x1 y1]    (only items with a point in the box; default the corner box). Edits in place.
They count as open links (DRC sees two copper pieces of one net) but carry nothing."""
import sys, re, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; b.BuildConnectivity(); c = b.GetConnectivity()
BOX = tuple(map(float, sys.argv[2:6])) if len(sys.argv) > 5 else (262.0, 0.0, 338.5, 121.0)
SUP = re.compile(r"^(GND|\+.*|VMOT|VMOT_(F|P|S|RAW)|VIN_(F|P|S|RAW)|.*_3V3|.*_5V|HDMI_5V.*|USBA\d_VBUS|VBUS_C|V3IN|VDDA|CM5_VBAT|M\d+_(5V|VCC|VG))$")
inb = lambda p: BOX[0] <= MM(p.x) <= BOX[2] and BOX[1] <= MM(p.y) <= BOX[3]
dead, seen = [], set()
for t in b.GetTracks():
    if not SUP.match(t.GetNetname()) or t.m_Uuid.AsString() in seen: continue
    if not any(inb(p) for p in ([t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()])): continue
    items = list(c.GetConnectedItems(t)) + [t]
    for i in items: seen.add(i.m_Uuid.AsString())
    if any(i.Type() in (pcbnew.PCB_PAD_T, pcbnew.PCB_ZONE_T) for i in items): continue
    dead += [i for i in items if i.Type() in (pcbnew.PCB_TRACE_T, pcbnew.PCB_VIA_T, pcbnew.PCB_ARC_T)]
uniq = {i.m_Uuid.AsString(): i for i in dead}
print("floating supply copper removed:", len(uniq), sorted({i.GetNetname() for i in uniq.values()}))
for i in uniq.values(): b.Remove(i)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b); print("saved")
