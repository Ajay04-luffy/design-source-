"""Hand-designed power blocks (plain python data; build2.py turns them into footprints and copper).
Each block: block(name) -> (tile, copper).  tile = tiles.Tile with every member placed in local mm (template parts fixed, small
parts placed next to their pads by the tile placer); copper = list of ops in local mm:
  ("zone", net, layer, [(x, y), ...]) ("track", net, layer, [(x, y), ...], width) ("via", net, x, y)
Blocks: four TPS54560 bucks, the TPS62933 3.3 V buck, and the two input chains (VIN 24 V, VMOT 24-48 V).
Layout rules applied (TI SLVSBN0 section 11, TPS62933 layout example; TPS2493 / LM74700 datasheets):
  input capacitors beside VIN and GND with their ground on vias next to the pads; catch diode cathode on the switch-node area next
  to SW, anode on ground vias; inductor directly on the switch node; boot capacitor across BOOT-SW over the package; feedback,
  compensation and timing parts on the quiet side (pins 3-6), placed by the tile placer; VIN tied to its plane with 4 vias."""
import json, os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tiles
from tiles import parts, Tile
CL = {c["name"]: c["members"] for c in json.load(open(f"{tiles.ROOT}/mainboard/clusters.json"))}
rect = lambda x0, y0, x1, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
FPX = lambda ref: tiles.fps[parts[ref]["fp"]]

BUCK = {   # U: (input caps [100n first], output caps [100n last], inductor, diode, boot cap, input plane)
    "U7": (["C36", "C34", "C35"], ["C40", "C41", "C42", "C43", "C44"], "L1", "D11", "C37", "+24V"),
    "U8": (["C47", "C45", "C46"], ["C51", "C52", "C53", "C54", "C55"], "L2", "D13", "C48", "+24V"),
    "U9": (["C58", "C56", "C57"], ["C62", "C63", "C64", "C65", "C66"], "L3", "D15", "C59", "+24V"),
    "U13": (["C102", "C100", "C101"], ["C106", "C107", "C108"], "L5", "D21", "C103", "VMOT")}

def reserve(t, cp):
    """keep the tile placer's small parts off the block's own copper areas and vias"""
    for op in cp:
        if op[0] == "zone":
            xs = [p[0] for p in op[3]]; ys = [p[1] for p in op[3]]; r = (min(xs), min(ys), max(xs), max(ys))
            t.rects["T" if op[2] == "F" else "B"].append(r)
        elif op[0] == "via":
            for sd in "TB": t.rects[sd].append((op[2] - 0.9, op[3] - 0.9, op[2] + 0.9, op[3] + 0.9))     # room for a neighbour's stub and via
    return t

def buck(u):
    cin, cout, L, D, CB, vin = BUCK[u]; t = Tile(u); cp = []
    pin = lambda ref, n: parts[ref]["pins"][n]
    SW, OUT = pin(u, "8"), pin(L, "2")
    t.add(u, 0, 0, 0, "TB")                                                                 # exposed-pad vias reach the back
    t.add(cin[0], -4.9, -1.1, 90, "T"); t.add(cin[1], -7.6, -1.2, 90, "T"); t.add(cin[2], -11.0, -1.2, 90, "T")
    t.add(CB, 0, -3.75, 0, "T")
    pdi = "PowerDI" in parts[D]["fp"]
    dx, dy = (4.9, -6.6) if pdi else (4.0, -6.6)
    t.add(D, dx, dy, 90, "T")
    db = tiles.box(D, dx, dy, 90); lb = FPX(L)["rot"]["0"]
    lx = db[2] + 0.4 - lb["x0"]; ly = -5.0; t.add(L, lx, ly, 0, "T")
    l1 = tiles.pad(L, "1", lx, ly, 0); l2 = tiles.pad(L, "2", lx, ly, 0); lr = lx + lb["x1"]
    cx = lr + 0.4 + 1.625; xs = []
    for c in cout:
        w = 1.625 if "1210" in parts[c]["fp"] else 0.8
        cx += (w - 1.625) if c == cout[-1] and w < 1 else 0
        t.add(c, cx, -3.6, 270, "T"); xs.append(cx); cx += 3.4
    # copper: input
    cp.append(("zone", vin, "F", rect(-14.6, -1.0, -3.7, 0.9) + [] ))
    cp.append(("zone", vin, "F", rect(-3.75, -0.94, -1.925, -0.34)))                       # tongue to pin 2 only
    for x in (-13.1, -14.1):
        for y in (-0.5, 0.4): cp.append(("via", vin, x, y))
    cp.append(("zone", "GND", "F", rect(-12.6, -4.6, -4.2, -2.0)))
    for x in (-11.0, -9.5, -8.0, -6.5, -5.0): cp.append(("via", "GND", x, -4.0))
    cp.append(("track", pin(u, "1"), "F", [(-2.7, -1.91), (-2.7, -3.75), (-0.775, -3.75)], 0.3))      # BOOT to the boot capacitor
    # switch node: pin 8, boot cap pad 2, diode cathode, inductor pad 1
    dp1 = tiles.pad(D, "1", dx, dy, 90)
    cp.append(("zone", SW, "F", rect(1.9, -2.3, 3.5, -1.5)))
    cp.append(("zone", SW, "F", rect(0.3, min(dp1[1] - 2.5, l1[1] - 2.1), l1[0] + 2.1, -2.3)))
    gy = dy - (2.86 if pdi else 2.0)                                                          # diode anode row
    gv = gy - (1.2 if pdi else 1.9)                                                            # vias beside the anode pad, not in it
    cp.append(("zone", "GND", "F", rect(dx - 2.0, gv - 0.5, dx + 2.0, gy + 0.75)))
    for x in (dx - 1.5, dx, dx + 1.5): cp.append(("via", "GND", x, gv))
    # output: inductor pad 2 to the capacitor row; capacitor grounds on vias
    cp.append(("zone", OUT, "F", rect(l2[0] - 1.0, -7.05, xs[-1] + 1.0, -4.5)))
    cp.append(("zone", "GND", "F", rect(xs[0] - 1.4, -2.8, xs[-1] + 1.0, -0.1)))
    for x in xs: cp.append(("via", "GND", x, -0.55))
    reserve(t, cp).fill(CL[u])
    return t, cp

def buck3v3():
    u = "U10"; t = Tile(u); cp = []
    t.add(u, 0, 0, 0, "T"); t.add("C68", -2.2, 1.0, 270, "T"); t.add("C67", -4.0, 1.0, 270, "T"); t.add("C69", 2.3, -0.2, 270, "T")
    t.add("L4", 4.0, 4.3, 0, "T"); t.add("C71", 8.6, 4.1, 270, "T"); t.add("C72", 10.8, 4.1, 270, "T"); t.add("C73", 12.7, 4.1, 270, "T")
    cp += [("track", "V3IN", "F", [(-0.74, 0.25), (-2.2, 0.225)], 0.3), ("track", "V3IN", "F", [(-2.2, 0.225), (-4.0, 0.05)], 0.6),
           ("track", "GND", "F", [(-0.74, 0.75), (-1.5, 1.5), (-2.2, 1.775)], 0.3),
           ("zone", "GND", "F", rect(-4.8, 1.45, -1.6, 2.6)), ("via", "GND", -4.2, 3.0), ("via", "GND", -3.2, 3.0), ("via", "GND", -2.2, 3.0),
           ("zone", "B3_SW", "F", [(0.5, 0.65), (2.95, 0.65), (2.95, 5.55), (0.95, 5.55), (0.95, 1.1), (0.5, 1.1)]),   # covers C69 pad 2 too
           ("track", "B3_BST", "F", [(0.74, 0.25), (1.4, 0.25), (1.4, -0.5), (2.3, -0.975)], 0.2),
           ("zone", "+3V3", "F", rect(5.0, 2.1, 13.4, 3.7)), ("via", "+3V3", 9.7, 1.5), ("via", "+3V3", 11.7, 1.5), ("via", "+3V3", 13.4, 1.5),
           ("zone", "GND", "F", rect(7.6, 4.6, 13.4, 6.1)), ("via", "GND", 8.6, 6.5), ("via", "GND", 10.8, 6.5), ("via", "GND", 12.7, 6.5)]
    reserve(t, cp).fill(CL[u]); return t, cp

CHAIN = {  # connector, fuse, ideal-diode controller, its 2 FETs, damping cap, 1u, sense R, hot-swap controller, switch FET, zener, rail parts
    "VIN": dict(J="J1", F="F1", U="U1", Q=("Q1", "Q2"), C="C3", R="R1", H="U2", S="Q3", Z="D1", rail=["C11", "D4", "C10"], OUT="+24V"),
    "VMOT": dict(J="J2", F="F2", U="U3", Q=("Q4", "Q5"), C="C16", R="R17", H="U4", S="Q6", Z="D6", rail=["C26", "C27", "C23", "C24", "C25"], OUT="VMOT")}

def chain(kind):
    k = CHAIN[kind]; t = Tile(kind); cp = []; P = lambda r, n: parts[r]["pins"][n]
    t.add(k["J"], 5.5, 0, 90, "TB"); t.add(k["F"], 15.0, 0, 0, "TB")
    q1, q2 = k["Q"]; t.add(q1, 35.6, -0.8, 0, "T"); t.add(q2, 35.6, 5.8, 0, "T")
    t.add(k["C"], 37.0, 14.5, 0, "TB"); t.add(k["R"], 44.8, 2.5, 0, "T"); t.add(k["S"], 58.0, 2.5, 180, "TB")      # nothing on the back under the 10 x 11 mm tab: no via room there
    RAW, F_, PP, S_ = P(k["J"], "1"), P(k["F"], "2"), P(q1, "5"), P(k["R"], "2")
    qp = tiles.pad(q1, "1", 35.6, -0.8, 0)[0]; pw = 0.5 if "TDSON" in parts[q1]["fp"] else 0.5
    cp.append(("zone", RAW, "F", rect(4.0, -0.5, 20.0, 5.5))); cp.append(("zone", RAW, "B", rect(4.0, -0.5, 20.0, 5.5)))   # through-hole: both sides
    cp.append(("zone", F_, "F", rect(23.0, -3.5, qp + pw, 8.6))); cp.append(("zone", F_, "B", rect(23.0, -3.5, qp - 0.6, 8.6)))  # second layer
    for y in (-2.9, -2.0, -1.1, 3.9, 4.8, 5.7): cp.append(("via", F_, qp - 1.05, y))                 # 6 vias beside the source pins
    for q, y in ((q1, -0.8), (q2, 5.8)):                                             # gate pins sit inside the source area: via to the back
        g = tiles.pad(q, "4", 35.6, y, 0); cp += [("via", P(q, "4"), g[0] - 1.25, g[1]), ("track", P(q, "4"), "F", [g, (g[0] - 1.25, g[1])], 0.3)]
    tab = tiles.pad(q1, "5", 35.6, -0.8, 0)[0]
    cp.append(("zone", PP, "F", rect(tab - 2.1, -3.1, 42.5, 8.5))); cp.append(("zone", PP, "F", rect(35.5, 8.5, 38.5, 15.6)))
    cp.append(("zone", S_, "F", rect(47.0, -0.7, 52.5, 5.7)))
    out = k["OUT"]
    cp.append(("zone", out, "F", rect(63.0, -6.0, 69.0, 0.7))); cp.append(("zone", out, "F", rect(69.0, -6.0, 86.0, 7.0)))
    for x in [70.2 + 1.2 * i for i in range(13)]:
        for y in (-4.6, -3.2, -1.8, -0.4, 1.0, 2.4, 3.8, 5.2): cp.append(("via", out, round(x, 2), y))       # 104 vias to the In4 plane
    # rail capacitors below the output area
    rx = 64.6
    for c in k["rail"]:
        fp = parts[c]["fp"]
        if "CP_Radial" in fp: t.add(c, rx + 1.0, -11.8, 0, "TB"); cp.append(("zone", out, "F", rect(rx - 0.5, -12.8, rx + 2.5, -5.5))); rx += 11.0
        elif "D_SMC" in fp: t.add(c, rx + 3.0, -10.6, 90, "T"); rx += 8.6
        else: t.add(c, rx, -8.0, 90, "T"); rx += 3.6
    reserve(t, cp).fill([m for m in CL[k["U"]] + CL[k["H"]] + CL[k["S"]] if m not in t.pos])
    return t, cp

def heater():
    """+24V -> Q89 (LM74502 switch) -> +24V_HTR bus (F.Cu + B.Cu, 6 + 6 stitching vias) -> fuses F3/F4 -> HE0/HE1 terminals on the top
    board edge (wire entry outwards); low-side FETs Q90/Q91 under the terminals' minus side; flyback diodes across each output.
    Origin: Q89 centre. +24V enters from the left (area x -8..1.3, 24 plane vias)."""
    t = Tile("HTR"); cp = []
    t.add("Q89", 0, 0, 180, "T"); t.add("F3", 8.5, -4.0, 0, "T"); t.add("F4", 8.5, 4.0, 0, "T")
    t.add("J16", 14.0, -20.0, 0, "TB"); t.add("J17", 28.0, -20.0, 0, "TB")
    t.add("D26", 14.3, -12.5, 0, "T"); t.add("D28", 28.3, -12.5, 0, "T")
    t.add("Q90", 17.5, -4.0, 90, "T"); t.add("Q91", 31.5, -4.0, 90, "T")
    cp += [("zone", "+24V", "F", rect(-8.0, -2.3, 1.285, 2.3)), ("zone", "+24V", "F", rect(-8.0, -4.5, -2.9, 4.5))]
    cp += [("via", "+24V", x, y) for x in (-7.4, -6.2, -5.0, -3.8) for y in (-3.8, -2.6, -1.4, 1.4, 2.6, 3.8)]
    cp += [("zone", "+24V_HTR", "F", [(2.2, -1.3), (4.4, -1.3), (4.4, -5.7), (9.0, -5.7), (9.0, 5.7), (2.2, 5.7)]),     # gate corner left out
           ("zone", "+24V_HTR", "B", rect(2.2, -5.7, 9.0, 5.7)),                                                    # second layer for 16 A
           ("via", "HTR_GATE", 2.75, -3.75), ("track", "HTR_GATE", "F", [(2.75, -1.91), (2.75, -3.75)], 0.3)]
    cp += [("via", "+24V_HTR", 4.0, y) for y in (-0.8, 0.2, 1.2, 2.2, 3.2, 4.2)]                      # stitching at the FET end
    cp += [("via", "+24V_HTR", 8.3, y) for y in (-5.2, -4.2, -3.2, 3.2, 4.2, 5.2)]                      # stitching at the fuse end
    cp += [("zone", "HE0_P", "F", rect(9.8, -21.2, 13.4, -2.4)), ("zone", "HE0_N", "F", rect(15.2, -21.2, 19.8, -2.7)),
           ("zone", "HE1_P", "F", rect(9.9, 2.2, 27.2, 5.8)), ("zone", "HE1_P", "F", rect(23.6, -21.2, 27.2, 5.8)),
           ("zone", "HE1_N", "F", rect(29.2, -21.2, 33.8, -2.7))]
    for qx in (17.5, 31.5):                                                                            # low-side sources: ground area + 3 vias
        cp += [("zone", "GND", "F", rect(qx - 2.5, -1.0, qx + 1.2, 1.6))] + [("via", "GND", qx + d, 1.15) for d in (-1.9, -0.6, 0.7)]
    cp += [("via", "HE0_G", 20.9, -1.25), ("track", "HE0_G", "F", [(19.41, -1.25), (20.9, -1.25)], 0.3)]
    reserve(t, cp).fill([m for k in ("U26", "Q89", "J16", "J17", "Q90", "Q91", "J18", "J19", "R276") for m in CL[k] if m not in t.pos])
    return t, cp

def canpower():
    """+24V -> Q101 (LM74502 switch, E-stop only) -> 5 A fuse -> toolhead connector J53 pin 1."""
    t = Tile("CANP"); cp = []
    t.add("Q101", 0, 0, 180, "T"); t.add("F12", 8.5, 0.64, 0, "T"); t.add("J53", 16.6, 0.64, 0, "TB")
    cp += [("zone", "+24V", "F", rect(-8.0, -2.3, 1.285, 2.3))] + [("via", "+24V", x, y) for x in (-7.4, -6.2, -5.0, -3.8) for y in (-1.4, 0.0, 1.4)]
    cp += [("zone", "+24V_CAN_SW", "F", rect(2.2, -1.3, 7.1, 2.5)), ("zone", "+24V_CAN", "F", rect(9.9, -0.8, 17.6, 2.1))]
    reserve(t, cp).fill([m for k in ("U36", "Q101", "R401") for m in CL[k] if m not in t.pos])
    return t, cp

BLOCKS = {"U7": lambda: buck("U7"), "U8": lambda: buck("U8"), "U9": lambda: buck("U9"), "U13": lambda: buck("U13"),
          "U10": buck3v3, "VIN": lambda: chain("VIN"), "VMOT": lambda: chain("VMOT"), "HTR": heater, "CANP": canpower}

if __name__ == "__main__":
    for n, f in BLOCKS.items():
        t, cp = f(); b = t.bbox(); print(f"{n:5} parts {len(t.pos):3}  size {b[2] - b[0]:5.1f} x {b[3] - b[1]:5.1f}  copper ops {len(cp)}")
