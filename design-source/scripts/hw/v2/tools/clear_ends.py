"""Clear unlocked fan-out vias in front of the pair ends before the pair router runs (R2 attempt 2; LESSONS 49/55/78).
KiCad Python: clear_ends.py board.kicad_pcb jobs.json RADIUS_MM [dry]     ('dry': count only, nothing saved)
For every pad of a pair net on the parts named in the jobs (a / b), every via within RADIUS is removed with its stub chain back to the
first pad, junction or other via, unless the via or a stub is locked, belongs to a pair net, a supply net (supply_check.py's list) or a
high-current net, lies between the CM5 socket rows, or touches a protected area (cluster, driver row, power input, heaters). The single
nets cut here are listed; c3_route.sh re-routes them after the pairs, and ground pins get their plane via back from fanout.py planes."""
import sys, re, json, math, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; jobs = json.load(open(sys.argv[2])); R = float(sys.argv[3]); DRY = "dry" in sys.argv[4:]
PAIR = re.compile(r"^(CAM_D\d|DSI_D\d|DSI_C|HDMI_D\d|HDMI_CK|CAM_C)[PN]$|^(CM5_OTG|CM5_USB|HUB1|USBA\d|USBC|USBX|USB_MCU)_D[PM]$|^CAN[HL]$")
SUP = re.compile(r"^(GND_NEVER|\+.*|VMOT|VMOT_(F|P|S|RAW)|VIN_(F|P|S|RAW)|.*_3V3|.*_5V|HDMI_5V.*|USBA\d_VBUS|VBUS_C|V3IN|VDDA|CM5_VBAT|M\d+_(5V|VCC|VG))$")
HC = re.compile(r"^(VMOT|\+24V|VIN_)|^M\d+_O[AB][12]$|^M\d+_RS[AB]$|^BRK_|^HE\d_[PN]$|^B\w+_SW$|^\+12V_FAN$|^FAN\d_N$")
PROT = [(177.4, 108.4, 214.6, 145.6), (0, 153.0, 338.5, 220.5), (7.0, 7.0, 94.5, 50.83), (7.0, 111.0, 111.5, 149.9), (95.6, 0.17, 140.7, 46.5)]
# GND is cleared on purpose (its fan-out vias in front of pins closed the pair starts); fanout.py planes gives the pins a via back
refs = {j[k] for j in jobs for k in ("a", "b") if j[k] != "stub"}
ends = [(MM(p.GetPosition().x), MM(p.GetPosition().y)) for r in refs for p in b.FindFootprintByReference(r).Pads() if PAIR.match(p.GetNetname())]
rows = []
for r in ("J57", "J58"):
    f = b.FindFootprintByReference(r); ys = sorted({MM(p.GetPosition().y) for p in f.Pads()}); xs = [MM(p.GetPosition().x) for p in f.Pads()]
    rows.append((min(xs) - 0.3, ys[0] + 0.4, max(xs) + 0.3, ys[-1] - 0.4))
key = lambda p: (round(MM(p.x), 3), round(MM(p.y), 3))
inbox = lambda x, y, bx: bx[0] <= x <= bx[2] and bx[1] <= y <= bx[3]
pts = lambda t: [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
tr = collections.defaultdict(list); viapts = collections.defaultdict(set)
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T: viapts[t.GetNetname()].add(key(t.GetPosition()))
    else: tr[t.GetNetname()].append(t)
padpts = collections.defaultdict(set)
for p in b.GetPads(): padpts[p.GetNetname()].add(key(p.GetPosition()))
dead = {}; skipped = collections.Counter()
for v in b.GetTracks():
    if v.Type() != pcbnew.PCB_VIA_T: continue
    n = v.GetNetname(); x, y = MM(v.GetPosition().x), MM(v.GetPosition().y)
    if not any(math.hypot(x - ex, y - ey) < R for ex, ey in ends): continue
    if not n or PAIR.match(n) or SUP.match(n) or HC.search(n): skipped["pair / supply / high-current"] += 1; continue
    if v.IsLocked(): skipped["locked"] += 1; continue
    if any(inbox(x, y, r) for r in PROT) or any(inbox(x, y, r) for r in rows): skipped["protected area or socket rows"] += 1; continue
    ends_of = collections.defaultdict(list)
    for t in tr[n]:
        for p in (t.GetStart(), t.GetEnd()): ends_of[key(p)].append(t)
    chain = [v]; todo = [key(v.GetPosition())]; seen = set(); ok = True
    while todo:
        k = todo.pop()
        if k in seen: continue
        seen.add(k)
        for t in ends_of.get(k, []):
            if any(c is t for c in chain): continue
            if t.IsLocked() or any(inbox(MM(p.x), MM(p.y), r) for p in pts(t) for r in PROT): ok = False; break
            chain.append(t); o = key(t.GetEnd()) if key(t.GetStart()) == k else key(t.GetStart())
            # stop at a pad, a junction or another via (a via joining two tracks is not walked through)
            if o not in padpts[n] and o not in viapts[n] and len(ends_of.get(o, [])) == 2: todo.append(o)
        if not ok: break
    if not ok: skipped["locked or protected stub"] += 1; continue
    for t in chain: dead[t.m_Uuid.AsString()] = t
vs = [t for t in dead.values() if t.Type() == pcbnew.PCB_VIA_T]
print(f"{'DRY RUN: would clear' if DRY else 'cleared'} within {R} mm of pair ends: {len(vs)} vias, {len(dead) - len(vs)} stub tracks | skipped {dict(skipped)}")
print("single nets cut here (re-routed after the pairs by c3_route.sh):", sorted({t.GetNetname() for t in vs if t.GetNetname() != "GND"}),
      "| GND vias:", sum(1 for t in vs if t.GetNetname() == "GND"))
if not DRY:
    for t in dead.values(): b.Remove(t)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b)
