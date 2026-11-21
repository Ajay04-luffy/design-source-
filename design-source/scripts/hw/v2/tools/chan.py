"""One stepper-driver channel (TMC5160A + 8 bridge MOSFETs + sense + support parts + motor connector) as a hand-designed cluster.
Local coordinates in mm: origin = top-left of the 32 x 63.5 mm channel cell, x to the right, y down towards the board edge.
place(b, k, ox, oy) puts channel k (1..10) at board position (ox, oy); copper(b, k, ox, oy) adds the planned copper:
  - driver ground pins 6, 11, 12, 19, 30 tied to the exposed pad (pad has its own 9 vias)
  - signal pins 13-18 (CS, SCK, MOSI, MISO, STEP, DIR) escape to vias and on inner layers to ports at the top edge (y = 0.8)
  - VCC_IO pins 20-22 joined, one via to the +3V3 island on In4; VS pin 33 to VMOT vias and its 100 nF
  - per half-bridge: high-side tab on VMOT (14 vias), switch node area (F.Cu + B.Cu, 12 vias), low-side sources on a sense area,
    sense resistor ground with 6 vias, motor output strip 3.0 mm (2.5 mm at the connector) on B.Cu (OA1 changes to F.Cu with 9 vias)
Everything else inside the channel (gate network, bootstrap, charge pump, sense filter, VG/5V/VCC) is routed once by the router
on the cut-out board and then frozen as a template (see proof_chan.py).  Floorplan and reasons: hw/v2/LESSONS.md, circuit-review.md."""
import json, os, re
import kc
CW, CH = 32.0, 66.0
XD, YD = 15.0, 12.0                                    # driver centre
CX = {"A2": 5.0, "A1": 11.6, "B2": 18.2, "B1": 24.8}  # half-bridge column centres (pitch 6.6 mm)
YH, YLO = 28.4, 36.0                                   # v2.0 frame; real centres SY(): 29.0 / 38.25
def SY(y):
    """Floorplan v2.1: the high-side row moved 0.6 mm and everything from the switch node down 2.25 mm (room for the drain and
    switch-node vias beside the pads instead of inside them). Coordinates written below in the v2.0 frame pass through SY."""
    return y if y <= 22.9 else y + 0.6 if y <= 32.0 else y + 2.25
D1 = [p["ref"] for p in json.load(open(f"{kc.ROOT}/mainboard/partlist.json")) if p["sheet"] == "drv1"]
SHEET = {}
for p in json.load(open(f"{kc.ROOT}/mainboard/partlist.json")): SHEET.setdefault(p["sheet"], []).append(p["ref"])
def refmap(k): return dict(zip(D1, SHEET[f"drv{k}"]))
def netk(n, k): return re.sub(r"^M1_", f"M{k}_", n)

# drv1 reference -> (x, y, rotation, side)
P = {"U14": (XD, YD, 180, "F"),
     # gate network row, ordered like the driver pins so no track crosses another on F.Cu (pad 1 on top, towards the driver)
     "C119": (6.6, 21.0, 270, "F"), "R87": (8.3, 21.0, 270, "F"), "R88": (10.0, 21.0, 270, "F"),        # A2: CA2 HA2 (OA2) LA2
     "R86": (13.2, 21.0, 270, "F"), "R85": (14.9, 21.0, 270, "F"), "C117": (16.6, 21.0, 270, "F"),      # A1: LA1 (OA1) HA1 CA1
     "C125": (19.8, 21.0, 270, "F"), "R94": (21.5, 21.0, 270, "F"), "R95": (23.2, 21.0, 270, "F"),      # B2: CB2 HB2 (OB2) LB2
     "R93": (26.4, 21.0, 270, "F"), "R92": (28.1, 21.0, 270, "F"), "C123": (29.8, 21.0, 270, "F"),      # B1: LB1 (OB1) HB1 CB1
     "Q11": (CX["A2"], YH, 90, "F"), "Q12": (CX["A2"], YLO, 90, "F"), "Q9": (CX["A1"], YH, 90, "F"), "Q10": (CX["A1"], YLO, 90, "F"),
     "Q15": (CX["B2"], YH, 90, "F"), "Q16": (CX["B2"], YLO, 90, "F"), "Q13": (CX["B1"], YH, 90, "F"), "Q14": (CX["B1"], YLO, 90, "F"),
     "C122": (14.9, 45.0, 270, "B"), "C128": (28.6, 45.0, 270, "B"),        # 4.7 uF VMOT-GND, back side beside the sense resistors
     "R89": (5.34, 44.0, 0, "F"), "R96": (24.46, 44.0, 180, "F"),                                          # sense resistors
     "C118": (14.0, 39.0, 0, "B"), "C126": (15.8, 41.2, 180, "B"), "C120": (2.7, 47.5, 180, "B"), "C124": (27.1, 41.0, 0, "B"),   # 1 nF on outputs
     "J5": (10.6, 57.0, 90, "F"), "C129": (24.5, 56.0, 270, "F"),
     # sense filters, right of the driver ring
     "R90": (25.2, 8.0, 0, "F"), "C121": (25.2, 10.0, 0, "F"), "R91": (25.2, 12.0, 0, "F"),
     "R98": (28.8, 8.0, 0, "F"), "C127": (28.8, 10.0, 0, "F"), "R97": (28.8, 12.0, 0, "F"),
     # gate supply (VSA/12VOUT), 5VOUT, VCC
     "C109": (24.6, 16.5, 0, "F"), "R80": (28.6, 16.5, 0, "F"),
     # back side, directly under the pin rows (between the exposed pad and the fan-out): 5VOUT, VG 100 nF, VCC filter
     "C111": (19.2, 12.4, 90, "B"), "C110": (19.2, 15.5, 270, "B"), "C112": (10.8, 10.4, 90, "B"), "R81": (10.8, 17.4, 90, "B"),
     # left: charge pump, VCP, VS decoupling
     "C115": (6.5, 12.2, 90, "F"), "C116": (6.8, 15.8, 270, "F"), "C114": (10.6, 13.85, 90, "B"),     # VS 100 nF under the VS pin
     # top: pull-ups and VCC_IO decoupling (back side)
     "R82": (20.0, 2.4, 0, "B"), "R83": (5.0, 2.4, 0, "B"), "R84": (8.0, 2.4, 0, "B"), "C113": (12.0, 4.2, 0, "B")}
assert set(P) == set(D1), set(D1) ^ set(P)
PORTS = {}                                              # net (drv1 name) -> (x, y, layer) of the port at the top edge
KEEP = []                                               # router-only via keep-outs (board mm): sense areas must stay whole

def place(b, k, ox, oy):
    rm = refmap(k); fps = {}
    for r, (x, y, rot, side) in P.items():
        fps[r] = kc.place(b, rm[r], ox + x, oy + SY(y), rot, side)
    return fps

def copper(b, k, ox, oy):
    N = lambda n: netk(n, k)
    T = lambda n, layer, pts, w: kc.track(b, N(n), layer, [(ox + x, oy + SY(y)) for x, y in pts], w)
    Vv = lambda n, x, y, d=0.6: kc.via(b, N(n), ox + x, oy + SY(y), d)
    def Z(n, layer, pts, prio=20, name=None):
        q = [(ox + x, oy + SY(y)) for x, y in pts]
        if re.search(r"_RS[AB]$", n): KEEP.append(q)
        return kc.zone(b, N(n), layer, q, prio, name=f"hc {N(n)} {layer}")
    Vr = lambda n, x, y, d=0.6: kc.via(b, N(n), ox + x, oy + y, d)               # raw: already in the v2.1 frame
    Zr = lambda n, layer, pts, prio=20: kc.zone(b, N(n), layer, [(ox + x, oy + y) for x, y in pts], prio, name=f"hc {N(n)} {layer}")
    R = kc.rect
    # ---- driver: ground pins to the exposed pad (EP spans x 12.5..17.5, y 9.5..14.5) ----
    T("GND", "F", [(14.75, 7.84), (14.75, 9.9)], 0.3)                    # pin 19
    T("GND", "F", [(10.84, 11.75), (12.9, 11.75)], 0.3)                  # pin 30
    T("GND", "F", [(19.16, 12.25), (17.1, 12.25)], 0.3)                  # pin 6
    T("GND", "F", [(19.16, 9.75), (17.1, 9.75)], 0.3)                    # pin 11
    T("GND", "F", [(19.16, 9.25), (18.2, 9.25), (17.3, 9.75)], 0.25)     # pin 12
    # ---- signal escapes: pins 14/16/18 -> vias row a (y 6.0) -> In2 to the top; 13/15/17 -> row b (y 5.0) -> In3 ----
    for pin, n, x in ((14, "TMC_SCK", 17.25), (16, "TMC_MISO", 16.25), (18, "M1_DIR", 15.25)):
        T(n, "F", [(x, 7.84), (x, 6.0)], 0.15); Vv(n, x, 6.0, 0.5); T(n, "In2", [(x, 6.0), (x, 0.8)], 0.15); PORTS[n] = (x, 0.8, "In2")
    for pin, n, x in ((13, "M1_CS", 17.75), (15, "TMC_MOSI", 16.75), (17, "M1_STEP", 15.75)):
        T(n, "F", [(x, 7.84), (x, 5.0)], 0.15); Vv(n, x, 5.0, 0.5); T(n, "In3", [(x, 5.0), (x, 0.8)], 0.15); PORTS[n] = (x, 0.8, "In3")
    # ---- VCC_IO (pins 20-22) bar and via to the +3V3 island ----
    T("+3V3", "F", [(14.25, 7.84), (14.25, 6.9), (13.25, 6.9), (13.25, 7.84)], 0.3); T("+3V3", "F", [(13.75, 7.84), (13.75, 6.0)], 0.3)
    Vv("+3V3", 13.75, 6.0, 0.6)
    # ---- VS (pin 33) to two VMOT vias and C114 (pad 1 at 4.6, 14.65) ----
    T("VMOT", "F", [(10.84, 13.25), (9.0, 13.25)], 0.25); T("VMOT", "F", [(9.0, 13.25), (8.3, 13.95), (2.9, 13.95)], 0.3)
    Vv("VMOT", 8.3, 13.95); Vv("VMOT", 3.8, 13.95); Vv("VMOT", 2.9, 13.95)
    T("VMOT", "B", [(8.3, 13.95), (9.4, 14.8), (10.6, 14.8)], 0.4)              # to C114 pad 1 (back, 1.5 mm from the VS pin)
    T("GND", "B", [(10.6, 12.9), (12.8, 12.9)], 0.4)                             # C114 pad 2 to the exposed pad
    # ---- half-bridges ----
    for h, cx in CX.items():
        # high side: tab = VMOT. F.Cu area over the tab and 1.4 mm above it; 5 + 9 vias to In4 (VMOT island) and the B.Cu VMOT area
        Zr("VMOT", "F", [(cx - 1.9, 23.0), (cx + 1.9, 23.0), (cx + 1.9, 25.675), (cx + 2.205, 25.675), (cx + 2.205, 30.225),
                         (cx - 2.205, 30.225), (cx - 2.205, 25.675), (cx - 1.9, 25.675)])   # tab + 2.7 mm above it, narrower there (gate corridors)
        for y in (23.45, 24.3, 25.15):
            for dx in (-1.6, -0.8, 0, 0.8, 1.6): Vr("VMOT", cx + dx, y)          # 15 vias beside the pad, none in it
        # switch node: high-side sources + low-side tab; 3 vias between them + 9 in the low-side tab, to the B.Cu output area
        o = {"A2": "M1_OA2", "A1": "M1_OA1", "B2": "M1_OB2", "B1": "M1_OB1"}[h]
        Z(o, "F", [(cx - 2.4, 30.45), (cx + 1.4, 30.45), (cx + 1.4, 32.0), (cx + 2.4, 32.0), (cx + 2.4, 37.6), (cx - 2.4, 37.6)])
        Z(o, "B", R(cx - 2.4, 31.6, cx + 2.4, 37.8))
        for y in (32.9, 33.7, 34.5):                                              # band between high-side sources and low-side tab
            for dx in (-1.6, -0.8, 0, 0.8, 1.6): Vr(o, cx + dx, y)               # 15 vias, none in a pad
    Zr("VMOT", "B", R(2.6, 22.8, 27.2, 30.9), 19)
    # bridge 4.7 uF: pad 1 VMOT from two vias above it, pad 2 GND to vias below (beside the pads)
    for (x, vx, gx) in ((14.9, (14.2, 15.2), (14.4, 15.4)), (28.6, (29.5,), (28.6, 29.6))):
        for v in vx: Vv("VMOT", v, 42.4); T("VMOT", "B", [(v, 42.4), (x, 43.525)], 0.6)
        for g in gx: Vv("GND", g, 47.75); T("GND", "B", [(x, 46.475), (g, 47.75)], 0.6)
    # low-side sources -> sense areas -> sense resistors (pad 1 = RSx, pad 2 = GND with 6 vias each)
    Z("M1_RSA", "F", [(1.4, 38.3), (6.25, 38.3), (6.25, 39.6), (9.2, 39.6), (9.2, 38.3), (12.85, 38.3), (12.85, 41.8), (3.5, 41.8), (3.5, 45.95), (1.4, 45.95)])
    Z("M1_RSB", "F", [(15.8, 38.3), (19.45, 38.3), (19.45, 39.6), (22.4, 39.6), (22.4, 38.3), (26.05, 38.3), (26.05, 39.6), (28.6, 39.6),
                     (28.6, 45.95), (26.3, 45.95), (26.3, 41.8), (15.8, 41.8)])
    for x0 in (6.9, 20.1):
        Z("GND", "F", R(x0, 42.1, x0 + 2.8, 46.0), 20)
        for x in (x0 + 0.3, x0 + 2.5):
            for y in (42.8, 44.0, 45.2): Vv("GND", x, y)
    # motor output strips to the connector (J5 pins: 1 OA1 (10.6,57) 2 OA2 (10.6,54) 3 OB1 (13.6,57) 4 OB2 (13.6,54))
    T("M1_OA2", "B", [(5.0, 37.0), (5.0, 54.0)], 3.0); T("M1_OA2", "B", [(5.0, 54.0), (10.6, 54.0)], 2.5)
    T("M1_OA1", "B", [(11.6, 37.0), (11.6, 47.6)], 3.0)
    for dx in (-1.0, 0, 1.0):
        for y in (46.2, 47.2, 48.2): Vv("M1_OA1", 11.6 + dx, y)
    T("M1_OA1", "F", [(11.6, 46.0), (11.6, 48.4)], 3.0); T("M1_OA1", "F", [(11.6, 48.4), (8.2, 51.8), (8.2, 57.0), (10.6, 57.0)], 2.5)
    T("M1_OB2", "B", [(18.2, 37.0), (18.2, 54.0)], 3.0); T("M1_OB2", "B", [(18.2, 54.0), (13.6, 54.0)], 2.5)
    T("M1_OB1", "B", [(24.8, 37.0), (24.8, 46.0)], 3.0); T("M1_OB1", "B", [(24.8, 46.0), (21.5, 49.3), (21.5, 57.0), (13.6, 57.0)], 2.5)
    # bulk 100 uF: pad 1 VMOT (24.5, 51.8), pad 2 GND (24.5, 60.2) (v2.0 frame)
    for n, yc in (("VMOT", 51.8), ("GND", 60.2)):                                # vias beside the pads (under the can), not in them
        for y in (yc - 1.2, yc, yc + 1.2): Vv(n, 26.45, y); T(n, "F", [(24.5, y), (26.45, y)], 0.8)
    # 1 nF output capacitors on B.Cu: pad 1 sits on the strip, pad 2 gets a ground via
    for (x0, y0), (x1, y1) in (((14.775, 39.0), (14.9, 40.0)), ((15.025, 41.2), (14.9, 40.0)), ((1.925, 47.5), (1.0, 47.5)), ((27.875, 41.0), (29.4, 41.0))):
        T("GND", "B", [(x0, y0), (x1, y1)], 0.4)
    for x1, y1 in ((14.9, 40.0), (1.0, 47.5), (29.4, 41.0)): Vv("GND", x1, y1)
    # Kelvin sense lines on In5 from the sense resistor pads to the filters beside the driver (pairs kept together)
    Vv("M1_RSA", 2.38, 40.9, 0.5); Vv("M1_RSB", 27.5, 39.9, 0.5)
    T("M1_RSA", "In5", [(2.38, 40.9), (1.3, 39.8), (1.3, 3.8), (22.9, 3.8), (22.9, 8.0)], 0.2)
    T("GND", "In5", [(7.2, 42.8), (0.6, 42.8), (0.6, 3.2), (23.5, 3.2), (23.5, 12.0)], 0.2)
    T("M1_RSB", "In5", [(27.5, 39.9), (30.8, 39.9), (30.8, 12.0), (27.0, 12.0)], 0.2)
    T("GND", "In5", [(22.6, 45.2), (31.4, 45.2), (31.4, 8.0), (27.0, 8.0)], 0.2)
    for n, x, y in (("M1_RSA", 22.9, 8.0), ("GND", 23.5, 12.0), ("M1_RSB", 27.0, 12.0), ("GND", 27.0, 8.0)): Vv(n, x, y, 0.5)
    T("M1_RSA", "F", [(22.9, 8.0), (24.425, 8.0)], 0.25); T("GND", "F", [(23.5, 12.0), (24.425, 12.0)], 0.25)
    T("M1_RSB", "F", [(27.0, 12.0), (28.025, 12.0)], 0.25); T("GND", "F", [(27.0, 8.0), (28.025, 8.0)], 0.25)
    for x0, y0 in ((23.95, 12.0), (27.45, 8.0)): kc.no_pour(b, ox + x0, oy + y0, 1.1, f"kelvin M{k}")   # the low-side sense via must not touch the planes
    # +12V_GATE port: R80 pad 1 -> via -> In3 to the top edge
    T("+12V_GATE", "F", [(27.825, 16.5), (27.0, 17.4)], 0.3); Vv("+12V_GATE", 27.0, 17.4)
    T("+12V_GATE", "In3", [(27.0, 17.4), (31.0, 13.4), (31.0, 0.8)], 0.3); PORTS["+12V_GATE"] = (31.0, 0.8, "In3")
    return PORTS

def planes(b, ox, oy, w=CW, top_3v3=9.75):
    """In4 split inside the channel band: +3V3 island above y = top_3v3, VMOT below (0.5 mm gap). In1/In6 ground are board-wide."""
    kc.zone(b, "+3V3", "In4", kc.rect(ox, oy, ox + w, oy + top_3v3), 1, name="+3V3 band", clr=0.3, full=False)
    kc.zone(b, "VMOT", "In4", kc.rect(ox, oy + top_3v3 + 0.5, ox + w, oy + CH), 1, name="VMOT band", clr=0.3, full=False)
