"""Phase B: build hw/v2/mainboard.kicad_pcb from hw/v2/placement.json. Run with KiCad's Python: build2.py
Footprints, ten stepper channels with their frozen copper (chan.py + the routed proof, see freeze in chan_copy.py), MCU cluster fan-out,
power-block copper, planes: In1/In6 ground; In4 split = +3V3 everywhere, +24V power column (+ heater and toolhead switches),
VMOT (motor-supply chain, gate buck, left corridor, driver band below the +3V3 strip), +3V3 strip from the 3.3 V buck."""
import sys, os, json, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc, chan, mcu, chan_copy, mcu_copy
OUT = f"{kc.ROOT}/v2/mainboard.kicad_pcb"
pl = json.load(open(f"{kc.ROOT}/v2/placement.json")); W, H = pl["board"]; BX0, BY0, CW, CH, NCH = pl["band"]
b = kc.new_board({n for p in kc.PARTS.values() for n in p["pins"].values() if n})
kc.outline(b, 0, 0, W, H)
for i, (x, y) in enumerate(((4, 4), (W - 4, 4), (4, H - 4), (W - 4, H - 4)), 1):
    fp = pcbnew.FootprintLoad(f"{kc.KFP}/MountingHole.pretty", "MountingHole_3.2mm_M3_Pad_Via"); fp.SetReference(f"H{i}"); fp.SetPosition(kc.V(x, y)); b.Add(fp)
    for pd in fp.Pads(): pd.SetNet(kc.net(b, "GND"))
mx, my, mw, mh = pl["place"]["_cm5_module"]
for i, (x, y) in enumerate(((3.5, 3.5), (mw - 3.5, 3.5), (3.5, mh - 3.5), (mw - 3.5, mh - 3.5)), 5):
    fp = pcbnew.FootprintLoad(f"{kc.KFP}/MountingHole.pretty", "MountingHole_2.7mm_M2.5_Pad"); fp.SetReference(f"H{i}"); fp.SetPosition(kc.V(mx + x, my + y)); b.Add(fp)
    for pd in fp.Pads(): pd.SetNet(kc.net(b, "GND"))
for a, c in (((0, 0), (mw, 0)), ((mw, 0), (mw, mh)), ((mw, mh), (0, mh)), ((0, mh), (0, 0))):
    for lay in (pcbnew.F_Fab, pcbnew.F_SilkS):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(kc.V(mx + a[0], my + a[1])); s.SetEnd(kc.V(mx + c[0], my + c[1])); s.SetLayer(lay); s.SetWidth(kc.mm(0.15)); b.Add(s)
for ref, (x, y, r, sd) in pl["place"].items():
    if not ref.startswith("_"): kc.place(b, ref, x, y, r, "B" if sd == "B" else "F")
# channels: placement + frozen routed copper of the proven channel
for k in range(1, NCH + 1):
    ox, oy = BX0 + (k - 1) * CW, BY0
    chan.place(b, k, ox, oy); chan_copy.apply(b, k, ox, oy)
    kc.track(b, "+12V_GATE", "In3", [(ox + 31.0, oy + 0.8), (ox + 31.0, oy - 0.6)], 0.3); kc.via(b, "+12V_GATE", ox + 31.0, oy - 0.6)
kc.track(b, "+12V_GATE", "In5", [(BX0 + 31.0, BY0 - 0.6), (BX0 + (NCH - 1) * CW + 31.0, BY0 - 0.6)], 0.4)       # gate-supply trunk
# MCU cluster
cx, cy = pl["mcu"]; mcu.place(b, cx, cy); mcu_copy.apply(b, cx, cy)        # fan-out + routed decoupling, frozen from the proof
# power blocks
for i, op in enumerate(pl["copper"]):
    if op[0] == "zone": kc.zone(b, op[1], op[2], [tuple(p) for p in op[3]], 30 + i % 200)     # distinct priorities: same-net overlaps are legal
    elif op[0] == "track": kc.track(b, op[1], op[2], [tuple(p) for p in op[3]], op[4])
    else: kc.via(b, op[1], op[2], op[3], 0.6)
# compute-module 5 V: one copper area over the six 5 V pins of J57, extended outwards, with three vias as the rail's end point
j = b.FindFootprintByReference("J57"); ps = [p for p in j.Pads() if p.GetNetname() == "+5V_CM5"]
xs = [kc.MM(p.GetPosition().x) for p in ps]; ys = [kc.MM(p.GetPosition().y) for p in ps]; bb0 = ps[0].GetBoundingBox(); hw = kc.MM(bb0.GetWidth()) / 2; hl = kc.MM(bb0.GetHeight()) / 2
y0 = ys[0]; XE = {r[4]: r[:4] for r in pl["regions"]}["U9"][0] + 35.5                                # along the top edge to the column the rail comes up in
kc.zone(b, "+5V_CM5", "F", kc.rect(min(xs) - hw, 3.2, max(xs) + hw, y0), 29, name="cm5 5V pins", clr=0.15)
kc.zone(b, "+5V_CM5", "F", kc.rect(min(xs) - hw, 0.9, XE + 1.0, 3.4), 28, name="cm5 5V pins", clr=0.15)
for dx in (-0.8, 0.0): kc.via(b, "+5V_CM5", XE + dx, 2.15, 0.6)
kc.track(b, "+5V_CM5", "F", [(XE, 58.4), (XE, 2.15)], 2.0)                 # 5 A from the buck inductor straight up beside the module
# CM5 sockets (0.4 mm pitch): ground pins tie inwards to a bar between the two pad rows, with vias every ~2.4 mm under the socket body.
# This keeps the outer side of each row free for the signal escapes (the general fan-out gave every ground pin its own outer via and
# the via field became a wall that no track could cross).
for jref in ("J57", "J58"):
    jf = b.FindFootprintByReference(jref); cy = kc.MM(jf.GetPosition().y)
    for sgn in (-1, 1):
        g = [p for p in jf.Pads() if p.GetNetname() == "GND" and (kc.MM(p.GetPosition().y) - cy) * sgn > 0]
        if not g: continue
        yb = cy + sgn * 0.55; xs_ = sorted(kc.MM(p.GetPosition().x) for p in g)
        for p in g: kc.track(b, "GND", "F", [(kc.MM(p.GetPosition().x), kc.MM(p.GetPosition().y)), (kc.MM(p.GetPosition().x), yb)], 0.15)
        kc.track(b, "GND", "F", [(xs_[0], yb), (xs_[-1], yb)], 0.3)
        n = max(2, int((xs_[-1] - xs_[0]) / 2.4) + 1)
        for i in range(n): kc.via(b, "GND", xs_[0] + (xs_[-1] - xs_[0]) * i / (n - 1), yb, 0.5)
# USB hub exposed pad (ground): four diagonal exits between the corner pins to vias - no vias inside the pad
u40 = b.FindFootprintByReference("U40"); ux, uy = kc.MM(u40.GetPosition().x), kc.MM(u40.GetPosition().y)
for sx in (-1, 1):
    for sy in (-1, 1):
        kc.track(b, "GND", "F", [(ux + sx * 1.6, uy + sy * 1.6), (ux + sx * 3.9, uy + sy * 3.9)], 0.25); kc.via(b, "GND", ux + sx * 3.9, uy + sy * 3.9, 0.5)
# planes
R = {r[4]: r[:4] for r in pl["regions"]}
for l in ("In1", "In6"): kc.zone(b, "GND", l, kc.rect(0.3, 0.3, W - 0.3, H - 0.3), 0, name=f"GND plane {l}", clr=0.3, full=False)
kc.zone(b, "+3V3", "In4", kc.rect(0.3, 0.3, W - 0.3, H - 0.3), 0, name="+3V3 plane", clr=0.3, full=False)
VT = pl["vmot_top"] - 1.0; VX1 = 113.0
kc.zone(b, "VMOT", "In4", [(0.3, VT), (VX1, VT), (VX1, BY0 - 1.0), (BX0 - 0.6, BY0 - 1.0), (BX0 - 0.6, BY0 + 10.25), (W - 0.3, BY0 + 10.25),
                           (W - 0.3, H - 0.3), (0.3, H - 0.3)], 1, name="VMOT plane", clr=0.3, full=False)
PX1 = 116.0; HX1 = max(R["HTR"][2], R["CANP"][2]) + 1.0; HY1 = max(R["HTR"][3], R["CANP"][3]) + 1.0
kc.zone(b, "+24V", "In4", [(0.3, 0.3), (HX1, 0.3), (HX1, HY1), (PX1, HY1), (PX1, VT - 1.0), (0.3, VT - 1.0)], 1, name="+24V plane", clr=0.3, full=False)
x0 = min(R["U8"][0], R["U9"][0]) - 1.0; x1 = max(R["U8"][2], R["U9"][2]) + 1.0; y0 = min(R["U8"][1], R["U9"][1]) - 1.0; y1 = max(R["U8"][3], R["U9"][3]) + 1.0
XS = x0 - 4.0                                                   # +24V strip along the top edge, down beside the CM5 module to the 5 V bucks
kc.zone(b, "+24V", "In4", [(HX1 - 1.0, 0.3), (XS + 3.5, 0.3), (XS + 3.5, y0), (x1, y0), (x1, y1), (XS, y1), (XS, 4.8), (HX1 - 1.0, 4.8)], 2, name="+24V strip", clr=0.3, full=False)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(OUT, b)
print(f"saved {OUT} | footprints {len(b.GetFootprints())} | tracks+vias {len(b.GetTracks())} | zones {len(b.Zones())}")
