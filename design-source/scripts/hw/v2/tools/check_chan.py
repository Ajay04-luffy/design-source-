"""Measure the routed channel cut-out (Phase A2 acceptance). Run with KiCad's Python: check_chan.py board.kicad_pcb [k ox oy]
Prints: high-current copper per family (narrowest scripted track; zone areas; via counts), router-made tracks on high-current nets,
gate-path widths, what sits in the driver's clear ring, decoupling distance per driver supply pin."""
import sys, os, re, math, collections, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chan
MM = pcbnew.ToMM
b = pcbnew.LoadBoard(sys.argv[1]); k = int(sys.argv[2]) if len(sys.argv) > 2 else 1
ox, oy = (float(sys.argv[3]), float(sys.argv[4])) if len(sys.argv) > 4 else (1.0, 1.0)
rm = chan.refmap(k); M = f"M{k}_"
HC = re.compile(rf"^{M}(O[AB][12]|RS[AB])$|^VMOT$")
tr = collections.defaultdict(list); vias = collections.Counter()
for t in b.GetTracks():
    n = t.GetNetname()
    if t.Type() == pcbnew.PCB_VIA_T: vias[(n, t.IsLocked())] += 1; continue
    tr[n].append((MM(t.GetWidth()), MM(t.GetLength()), t.IsLocked(), b.GetLayerName(t.GetLayer())))
print("High-current nets: scripted copper (min track width / zone areas / vias) and router extras")
for n in sorted(x for x in tr.keys() | {z.GetNetname() for z in b.Zones()} if HC.match(x)):
    s = [w for w, l, lk, _ in tr[n] if lk]; r = [(w, l) for w, l, lk, _ in tr[n] if not lk]
    za = [round(MM(MM(z.GetFilledArea())), 1) for z in b.Zones() if z.GetNetname() == n and z.GetZoneName().startswith("hc ")]
    print(f"  {n:10} scripted tracks min {min(s) if s else '-':>4} mm | zones {za} mm2 | vias {vias[(n, True)]} scripted + {vias[(n, False)]} router"
          f" | router tracks {len(r)}, widths {sorted({w for w, _ in r})}, total {sum(l for _, l in r):.1f} mm")
gate = re.compile(rf"^{M}(G?[HL][AB][12]|C[AB][12])$")
gw = sorted({w for n, v in tr.items() if gate.match(n) for w, *_ in v})
print("gate / bootstrap paths: widths used", gw, "| longest net", max((sum(l for _, l, *_ in v), n) for n, v in tr.items() if gate.match(n)))
for n in (f"{M}VG", f"{M}5V", f"{M}VCC", "+3V3", "+12V_GATE"):
    print(f"  supply {n:10} track widths {sorted({w for w, *_ in tr[n]})}, length {sum(l for _, l, *_ in tr[n]):.1f} mm, vias {vias[(n, True)] + vias[(n, False)]}")
# clear ring: 2.5 mm beyond the pad rows (pads reach +-4.9 mm) -> box +-7.4 mm around the driver centre
cx, cy = ox + chan.XD, oy + chan.YD; R = 7.4; u = b.FindFootprintByReference(rm["U14"])
own = {p.GetNetname() for p in u.Pads()}
inring = collections.Counter()
for t in b.GetTracks():
    pts = [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
    if any(abs(MM(p.x) - cx) < R and abs(MM(p.y) - cy) < R for p in pts): inring[(t.GetNetname() in own, "via" if t.Type() == pcbnew.PCB_VIA_T else "track")] += 1
foreign = [f.GetReference() for f in b.GetFootprints() if f.GetReference() != u.GetReference() and f.GetSide() == 0 and
           abs(MM(f.GetPosition().x) - cx) < R and abs(MM(f.GetPosition().y) - cy) < R]
print("ring +-7.4 mm: items of driver nets", {kk[1]: v for kk, v in inring.items() if kk[0]}, "| other nets", {kk[1]: v for kk, v in inring.items() if not kk[0]},
      "| top-side parts inside:", foreign)
def pad(ref, num):
    f = b.FindFootprintByReference(ref); p = next(q for q in f.Pads() if q.GetNumber() == num); return MM(p.GetPosition().x), MM(p.GetPosition().y)
u14 = [(MM(p.GetPosition().x), MM(p.GetPosition().y)) for p in u.Pads()]
cls = {"Default": 0.15}
thin = collections.Counter()
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T or t.IsLocked(): continue
    want = 0.3 if gate.match(t.GetNetname()) and "G" in t.GetNetname()[3:5] else 0.25 if gate.match(t.GetNetname()) or t.GetNetname() in (f"{M}VG", f"{M}5V", f"{M}VCC", "+3V3", "GND", "VMOT") or HC.match(t.GetNetname()) else 0.15
    if MM(t.GetWidth()) < want - 0.01:
        d = min(math.dist(q, (MM(e.x), MM(e.y))) for q in u14 for e in (t.GetStart(), t.GetEnd()))
        thin[(t.GetNetname(), round(MM(t.GetWidth()), 3), "at driver pin" if d < 1.2 else f"{d:.1f} mm from driver pins")] += 1
print("router tracks narrower than their class width:", dict(thin) or "none")
print("decoupling: straight distance driver pin -> capacitor pad (mm)")
for pin, cap, cp, what in (("21", "C113", "1", "VCC_IO 100n"), ("33", "C114", "1", "VS 100n"), ("34", "C116", "1", "VCP 100n"), ("4", "C109", "1", "VG 4.7u"),
                           ("4", "C110", "1", "VG 100n"), ("5", "C111", "1", "5VOUT 2.2u"), ("29", "C112", "1", "VCC 470n"), ("31", "C115", "2", "CPO 22n"), ("41", "C122", "1", "bridge 4.7u"), ("1", "C128", "1", "bridge 4.7u")):
    a = pad(rm["U14"], pin); c = pad(rm[cap], cp); print(f"  pin {pin:>2} {what:12} {math.dist(a, c):5.1f}")
