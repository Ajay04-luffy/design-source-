"""Add copper areas for compact high-current nets (motor outputs, sense, input chains, heaters, buck switch nodes, brake).
Run with KiCad's Python: hc_copper.py board.kicad_pcb   (idempotent: removes its own 'hc ...' zones first, refills, saves)
Each area is the convex hull of the net's pads on that outer layer, solid pad connection, own priority above the GND pour.
The fill keeps clearance to every other net, so the area only adds copper in parallel with the router's thin tracks.
shortcut: nets wider than MAXSPAN (rails such as +12V, +5V) are skipped and reported; they need hand-drawn copper."""
import sys, re, pcbnew
BRD = sys.argv[1]; board = pcbnew.LoadBoard(BRD); mm = pcbnew.FromMM; MM = pcbnew.ToMM; MAXSPAN = 45.0
HC = re.compile(r"^M\d+_O[AB][12]$|^M\d+_RS[AB]$|^(VIN|VMOT)_(RAW|F|P|S)$|^HE\d_[PN]$|^\+24V_HTR$|^\+24V_CAN(_SW)?$|^B\w+_SW$|^BRK_[RM]$|^\+12V_FAN$")
for z in list(board.Zones()):
    if z.GetZoneName().startswith("hc "): board.Remove(z)
def hull(pts):
    pts = sorted(set(pts)); cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0: lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0: up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]
pads = {}
for p in board.GetPads():
    n = p.GetNetname()
    if HC.match(n): pads.setdefault(n, []).append(p)
made = 0; skipped = []; prio = 10
for net in sorted(pads):
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        pts = []
        for p in pads[net]:
            if p.IsOnLayer(layer):
                b = p.GetBoundingBox(); e = mm(0.6)
                pts += [(b.GetLeft() - e, b.GetTop() - e), (b.GetRight() + e, b.GetTop() - e), (b.GetRight() + e, b.GetBottom() + e), (b.GetLeft() - e, b.GetBottom() + e)]
        if sum(1 for p in pads[net] if p.IsOnLayer(layer)) < 2: continue
        if MM(max(x for x, _ in pts) - min(x for x, _ in pts)) > MAXSPAN or MM(max(y for _, y in pts) - min(y for _, y in pts)) > MAXSPAN: skipped.append(net); continue
        z = pcbnew.ZONE(board); z.SetLayer(layer); z.SetNet(board.FindNet(net)); z.SetZoneName(f"hc {net}")
        o = z.Outline(); o.NewOutline()
        for x, y in hull(pts): o.Append(int(x), int(y))
        prio += 1; z.SetAssignedPriority(prio); z.SetMinThickness(mm(0.25)); z.SetLocalClearance(mm(0.25)); z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); board.Add(z); made += 1
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
print(f"copper areas added: {made} on {len(pads)} nets | skipped (span > {MAXSPAN} mm): {sorted(set(skipped))}")
