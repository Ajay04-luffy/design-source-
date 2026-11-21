"""Gate C2: re-place the CM5 / USB / HDMI corner by signal flow on a routed board. KiCad Python: corner.py in.kicad_pcb out.kicad_pcb
1. rip: signal tracks and vias inside BOX (power, plane and high-current nets are kept); whole nets of moved parts' signals.
2. move: hub U40 (+ crystal, CFG/PLL parts) between the CM5 USB pins and the USB-A jacks, ESD next to each jack, HDMI aux ESD U45
   next to J61, USB-C CC resistors, VBUS capacitor and ESD next to J54, camera J62 (+ its fuse and capacitor) west of the module
   above its CM5 pins.  Passives go to the nearest free spot (courtyard + 0.25 mm, no THT pad, no other-net copper area) near
   the pin they serve.
3. trim.py removes the track ends and vias the rip left hanging."""
import sys, re, math, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM, mm = pcbnew.ToMM, pcbnew.FromMM
BOX = (268.0, 0.0, 338.5, 121.0)
inb = lambda x, y: BOX[0] <= x <= BOX[2] and BOX[1] <= y <= BOX[3]
KEEP = re.compile(r"^(GND|\+.*|VMOT.*|VIN_.*|CM5_3V3|V3IN|VBUS_C|USBA\d_VBUS|HDMI_5V.*|CAM_3V3|B\w*_(SW|BST|FB|COMP|EN|RT|RC|SS)|BRK_.*|HE\d_.*)$")
WHOLE = re.compile(r"^(DSI_(D\d[PN]|C[PN])|CAM_(D\d[PN]|C[PN]|IO0|SCL|SDA)|HDMI_(SCL|SDA|CEC|HPD)|USBA\d_D[PM]|USBC_CC\d|HUB_\w+|CM5_USB_D[PM]|HUB1_D[PM])$")
pt = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))
# 1. rip
rip = []
for t in b.GetTracks():
    n = t.GetNetname()
    if KEEP.search(n) and not (n == "CM5_3V3" and not t.IsLocked()): continue      # CM5_3V3 router tracks crossed the new hub spot
    if WHOLE.search(n): rip.append(t); continue
    if t.Type() == pcbnew.PCB_VIA_T: ok = inb(MM(t.GetPosition().x), MM(t.GetPosition().y))
    else: ok = inb(MM(t.GetStart().x), MM(t.GetStart().y)) and inb(MM(t.GetEnd().x), MM(t.GetEnd().y))
    if ok: rip.append(t)
for t in rip: b.Remove(t)
print("ripped items:", len(rip))
# 2. move
def fp(r): return b.FindFootprintByReference(r)
def place(r, x, y, rot, side):
    f = fp(r)
    if (side == "B") != f.IsFlipped(): f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    f.SetPosition(pt(x, y)); f.SetOrientationDegrees(rot)
def court(f):
    return f.GetCourtyard(pcbnew.B_Cu if f.IsFlipped() else pcbnew.F_Cu).BBox()
MODULE = (263.0, 7.0, 318.5, 47.5)                               # CM5 module body above the board: no top-side parts
OBS = None; RING = None
KO = [(293.0, 18.0, 303.3, 27.9), (306.5, 27.5, 318.5, 33.6), (311.0, 27.5, 318.5, 47.0)]
def rect(bb): return (MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom()))
def build_obs():
    """obstacle rectangles per side near the corner: (owner ref or None, x0, y0, x1, y1)"""
    global OBS
    OBS = {"F": [], "B": []}; R = (BOX[0] - 12, BOX[1] - 12, BOX[2] + 12, BOX[3] + 12)
    near_box = lambda r: r[2] > R[0] and r[0] < R[2] and r[3] > R[1] and r[1] < R[3]
    for g in b.GetFootprints():
        c = rect(court(g))
        if near_box(c): OBS["B" if g.IsFlipped() else "F"].append((g.GetReference(), *c))
        for p in g.Pads():
            if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
                q = rect(p.GetBoundingBox())
                if near_box(q): OBS["B" if not g.IsFlipped() else "F"].append((g.GetReference(), *q))
    for t in b.GetTracks():
        q = rect(t.GetBoundingBox())
        if not near_box(q): continue
        if t.Type() == pcbnew.PCB_VIA_T: OBS["F"].append(("~" + t.GetNetname(), *q)); OBS["B"].append(("~" + t.GetNetname(), *q))
        elif t.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu): OBS["F" if t.GetLayer() == pcbnew.F_Cu else "B"].append(("~" + t.GetNetname(), *q))
def update_obs(f):
    r = f.GetReference()
    for k in OBS: OBS[k] = [o for o in OBS[k] if o[0] != r]
    OBS["B" if f.IsFlipped() else "F"].append((r, *rect(court(f))))
    for p in f.Pads():
        if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH): OBS["F" if f.IsFlipped() else "B"].append((r, *rect(p.GetBoundingBox())))
ZONES = [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)]
def free(f, gap=0.25):
    x0, y0, x1, y1 = rect(court(f)); x0 -= gap; y0 -= gap; x1 += gap; y1 += gap
    eb = b.GetBoardEdgesBoundingBox()
    if x0 < MM(eb.GetLeft()) + 0.5 or y0 < MM(eb.GetTop()) + 0.5 or x1 > MM(eb.GetRight()) - 0.5 or y1 > MM(eb.GetBottom()) - 0.5: return False
    if not f.IsFlipped() and x1 > MODULE[0] and x0 < MODULE[2] and y1 > MODULE[1] and y0 < MODULE[3]: return False
    side = "B" if f.IsFlipped() else "F"; r = f.GetReference(); nets = {p.GetNetname() for p in f.Pads()}
    if r != "U40" and RING and x1 > RING[0] and x0 < RING[2] and y1 > RING[1] and y0 < RING[3]: return False   # 2.5 mm clear ring around the hub, both sides
    for k in KO:                                                  # pair corridors out of the hub (upstream north-west, downstream east then south)
        if r.startswith(("C", "R", "Y")) and x1 > k[0] and x0 < k[2] and y1 > k[1] and y0 < k[3]: return False
    for o in OBS[side]:
        if o[0] == r or (o[0].startswith("~") and o[0][1:] in nets and False): continue
        if o[3] > x0 and o[1] < x1 and o[4] > y0 and o[2] < y1: return False
    lay = pcbnew.B_Cu if f.IsFlipped() else pcbnew.F_Cu
    for z in ZONES:
        if z.GetLayer() != lay or z.GetNetname() in nets: continue
        zb = rect(z.GetBoundingBox())
        if zb[2] > x0 and zb[0] < x1 and zb[3] > y0 and zb[1] < y1:
            for p in f.Pads():
                if z.Outline().Collide(p.GetPosition(), mm(0.6)): return False
    return True
def near(r, tx, ty, sides=("B", "F"), rots=(0, 90, 180, 270), rmax=8.0, pad=None):
    """put part r at the free spot closest to (tx, ty); 'pad' = its pin that should face the target (shortest pin distance)"""
    f = fp(r); best = None
    for side in sides:
        for k in range(0, int(rmax / 0.25) + 1):
            rad = k * 0.25; nstep = max(1, int(2 * math.pi * rad / 0.25))
            for s in range(nstep):
                x, y = tx + rad * math.cos(2 * math.pi * s / nstep), ty + rad * math.sin(2 * math.pi * s / nstep)
                for rot in rots:
                    place(r, round(x / 0.05) * 0.05, round(y / 0.05) * 0.05, rot, side)
                    if not free(f): continue
                    q = next((p for p in f.Pads() if p.GetNumber() == pad), None) if pad else None
                    cost = rad + (math.hypot(MM(q.GetPosition().x) - tx, MM(q.GetPosition().y) - ty) if q else 0) + (0.5 if side != sides[0] else 0)
                    if best is None or cost < best[0]: best = (cost, x, y, rot, side)
            if best and best[0] <= rad: break
        if best and best[4] == sides[0]: break
    if not best: print("NO SPOT", r); place(r, *PARKED[r]); return False
    place(r, round(best[1] / 0.05) * 0.05, round(best[2] / 0.05) * 0.05, best[3], best[4]); update_obs(f); return True
def pin(r, n):
    p = next(p for p in fp(r).Pads() if p.GetNumber() == n); return MM(p.GetPosition().x), MM(p.GetPosition().y)
def facing(r, x, y, side, want):
    """rotation for part r at (x, y) on side that puts each pin of 'want' {pin: (dx, dy) direction} on that side of the centre"""
    for rot in (0, 90, 180, 270):
        place(r, x, y, rot, side)
        if all((pin(r, n)[0] - x) * dx + (pin(r, n)[1] - y) * dy > 0.5 for n, (dx, dy) in want.items()): return rot
    raise SystemExit(f"no rotation for {r}")
# hub: upstream pins (30/31) face the CM5 socket (north-west), downstream pins (1-9) face the USB-A jacks (east)
HX, HY = 303.5, 31.0                                             # back side, under the module: free on both sides for fan-out vias
facing("U40", HX, HY, "B", {"31": (0, -1), "4": (1, 0)})
# move away the parts that are pushed out first (they get re-placed below), so the spots are free
PARK = ["Y2", "C382", "C383", "C384", "C385", "C386", "C387", "C388", "C389", "C390", "R405", "R406", "R407", "R408", "R409", "R410", "R411",
        "R412", "R413", "U41", "U42", "U45", "R402", "R403", "C376", "C399", "F16", "U37"]
PARKED = {r: (20 + 4 * i, 215.0, 0, "B") for i, r in enumerate(PARK)}
for i, r in enumerate(PARK): place(r, 20 + 4 * i, 215.0, 0, "B")        # parking row (bottom edge), all re-placed below
build_obs(); update_obs(fp("U40"))
_h = rect(court(fp("U40"))); RING = (_h[0] - 2.5, _h[1] - 2.5, _h[2] + 2.5, _h[3] + 2.5)
# ESD: flow-through, next to each jack's data pins
near("U41", 321.0, 47.0, ("B",), (90, 270), 3.0)
near("U42", 321.0, 66.2, ("B",), (90, 270), 3.0)
# crystal next to XI/XO, then hub passives at the pin they serve
xi = pin("U40", "33"); near("Y2", xi[0] - 1.0, xi[1] - 4.8, ("B",), (0, 90, 180, 270), 8.0)
for r, n in (("C389", "HUB_XI"), ("C390", "HUB_XO"), ("C387", "HUB_PLLFILT"), ("R405", "HUB_RBIAS"), ("C386", "HUB_CRFILT"), ("R409", "HUB_CFG0"),
             ("R410", "HUB_CFG1"), ("R413", "HUB_RST"), ("C388", "HUB_RST"), ("R412", "HUB_NR0"), ("R411", "HUB_NR1"), ("R406", "HUB_P4P"),
             ("R407", "HUB_P4M"), ("R408", "HUB_OCS")):
    src = "Y2" if r in ("C389", "C390") else "U40"                    # load capacitors sit at the crystal
    hp = next(p for p in fp(src).Pads() if p.GetNetname() == n)
    tp = next(p.GetNumber() for p in fp(r).Pads() if p.GetNetname() == n)
    near(r, MM(hp.GetPosition().x), MM(hp.GetPosition().y), ("B",), (0, 90, 180, 270), 9.0, tp) or \
        near(r, MM(hp.GetPosition().x), MM(hp.GetPosition().y), ("B",), (0, 90, 180, 270), 16.0, tp)
for r, n in (("C382", "5"), ("C383", "15"), ("C384", "23"), ("C385", "29")):                        # +3V3 decoupling at the supply pins
    x, y = pin("U40", n); near(r, x, y, ("B",), (0, 90, 180, 270), 9.0, "1") or near(r, x, y, ("B",), (0, 90, 180, 270), 16.0, "1")
# USB-C: CC resistors and VBUS capacitor behind the receptacle (back side, within 3 mm of the pins)
near("R402", 327.6, 32.6, ("B",), (0, 90, 180, 270), 3.0, "1")
near("R403", 327.6, 29.1, ("B",), (0, 90, 180, 270), 3.0, "1")
near("C376", 327.2, 31.0, ("B",), (0, 90, 180, 270), 3.0, "1")
# USB-C ESD next to the receptacle (back side, data pins towards it)
near("U37", 325.0, 37.5, ("B",), (0, 90, 180, 270), 4.0)
# HDMI aux ESD next to the HDMI jack's DDC / CEC / HPD pins
near("U45", 326.5, 88.6, ("B", "F"), (0, 90, 180, 270), 6.0)
# camera: west of the module, pins facing the CM5 camera pins (pair order then matches end to end, no crossovers);
# the top edge was tried first: the module's mounting holes H5 / H6 sit right in front of the pins there
place("J62", 259.5, 21.0, 270, "F"); update_obs(fp("J62"))
near("C399", *pin("J62", "22"), ("B", "F"), (0, 90, 180, 270), 4.0, "1")
near("F16", pin("J62", "22")[0] + 0.5, pin("J62", "22")[1] + 3.5, ("F", "B"), (0, 90, 180, 270), 6.0, "2")
for r in ["U40", "J62"] + PARK:
    f = fp(r); print(f"{r:5} {'B' if f.IsFlipped() else 'F'} {MM(f.GetPosition().x):7.2f} {MM(f.GetPosition().y):6.2f} rot {f.GetOrientationDegrees():.0f}")
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[2], b); print("saved", sys.argv[2], "- next: trim.py")
