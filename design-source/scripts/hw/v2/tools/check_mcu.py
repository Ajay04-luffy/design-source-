"""Phase A3 acceptance on the MCU cut-out. Run with KiCad's Python: check_mcu.py board.kicad_pcb ox oy
For every MCU pin: signal -> a copper item of its net ends outside the clear ring (2.5 mm beyond the pad ends, |x| or |y| > 15.925);
plane pin -> connected to a plane zone of its net; local pin (VCAP, VDDA, OSC) -> connected to its capacitor/crystal.
Also: nearest decoupling capacitor to each supply pin."""
import sys, os, math, collections, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcu
MM = pcbnew.ToMM
b = pcbnew.LoadBoard(sys.argv[1]); ox, oy = float(sys.argv[2]), float(sys.argv[3]); b.BuildConnectivity(); c = b.GetConnectivity()
u = b.FindFootprintByReference(mcu.U); RING = 13.425 + 2.5
res = collections.Counter(); bad = []
for p in u.Pads():
    n = p.GetNetname()
    if not n: res["no-connect"] += 1; continue
    items = c.GetConnectedItems(p)
    if n in mcu.PLANE:
        ok = any(i.Type() == pcbnew.PCB_ZONE_T and i.GetLayer() in (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu) for i in items); res["plane " + ("ok" if ok else "NOT on plane")] += 1
    elif n in mcu.INWARD:
        ok = any(i.Type() == pcbnew.PCB_PAD_T and i.GetParentFootprint().GetReference() != mcu.U for i in items); res["local " + ("ok" if ok else "OPEN")] += 1
    else:
        pts = [q for i in items if i.Type() in (pcbnew.PCB_TRACE_T, pcbnew.PCB_VIA_T) for q in ((i.GetStart(), i.GetEnd()) if i.Type() == pcbnew.PCB_TRACE_T else (i.GetPosition(),))]
        ok = any(max(abs(MM(q.x) - ox), abs(MM(q.y) - oy)) > RING for q in pts); res["signal " + ("escapes" if ok else "BOXED IN")] += 1
    if not ok: bad.append((p.GetNumber(), n))
print("MCU pins:", dict(res), "| failing:", bad[:20])
caps = [f for f in b.GetFootprints() if f.GetReference().startswith("C") and any(q.GetNetname() == "+3V3" for q in f.Pads())]
dist = []
for p in u.Pads():
    if p.GetNetname() != "+3V3": continue
    pp = (MM(p.GetPosition().x), MM(p.GetPosition().y))
    d, ref = min((math.dist(pp, (MM(q.GetPosition().x), MM(q.GetPosition().y))), f.GetReference()) for f in caps for q in f.Pads() if q.GetNetname() == "+3V3")
    dist.append((round(d, 1), p.GetNumber(), ref))
print("supply pin -> nearest +3V3 capacitor pad (mm): max", max(dist), "| all:", sorted(d for d, *_ in dist))
