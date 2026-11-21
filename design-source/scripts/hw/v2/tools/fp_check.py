"""Fan-out proof per fine-pitch part on the full board. KiCad Python: fp_check.py board.kicad_pcb U11,U14,...
Supply/ground pin: connected to its plane (pcbnew connectivity). Signal pin: has its own copper leaving the pad (track or via of
the same net touching it, or a same-net copper area). No-connect pins are counted separately."""
import sys, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); b.BuildConnectivity(); c = b.GetConnectivity()
PL = {"GND", "+3V3", "+24V", "VMOT"}; PLY = (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu)
ends = collections.defaultdict(list)
for t in b.GetTracks():
    ends[t.GetNetname()] += [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
areas = [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)]
for ref in sys.argv[2].split(","):
    f = b.FindFootprintByReference(ref); k = collections.Counter(); bad = []
    for p in f.Pads():
        n = p.GetNetname()
        if not n: k["no-connect"] += 1; continue
        if n in PL:
            ok = any(i.Type() == pcbnew.PCB_ZONE_T and i.GetLayer() in PLY for i in c.GetConnectedItems(p)); k["supply on plane" if ok else "supply NOT on plane"] += 1
        else:
            bb = p.GetBoundingBox(); ok = any(bb.Contains(q) for q in ends[n]) or any(z.GetNetname() == n and z.Outline().Contains(p.GetPosition()) for z in areas)
            k["signal escaped" if ok else "signal NOT escaped"] += 1
        if not ok: bad.append(f"{p.GetNumber()}:{n}")
    print(f"{ref:4} {f.GetValue()[:16]:16} {dict(k)} {bad[:8]}")
