"""MCU cluster: STM32H743 (U11, LQFP-176, 0.5 mm pitch) with its supply decoupling, VCAP, VDDA filter, crystal and NRST capacitor.
Local coordinates: origin = MCU centre. place(b, ox, oy) / copper(b, ox, oy).
Fan-out plan (rulebook 5.1/5.2), all by script:
  - every signal pin: straight F.Cu stub to a via in one of two staggered rows (r = 14.2 / 15.2 mm from the centre, i.e. 0.8 / 1.8 mm
    beyond the pad ends) and an inner-layer escape (In2 / In3) to r = 16.4 mm, outside the 2.5 mm clear ring
  - every supply, ground, VCAP, VDDA and crystal pin: stub inwards under the package body to a via (r = 10.9 mm); runs of such pins
    get their vias spread 1.0 mm apart; decoupling capacitors sit on the back directly inside, wired by script to those vias
Ground and +3V3 vias land on In1/In6 (ground) and the In4 +3V3 plane."""
import math
import kc
U = "U11"
PADC, PADO, PADI = 12.675, 13.425, 11.925
R1, R2, RESC, RIN = 14.2, 15.2, 16.4, 10.9
PLANE = {"GND", "+3V3"}
INWARD = {"VDDA", "VCAP1", "VCAP2", "OSC_IN", "OSC_OUT"}
def side(pin):
    n = int(pin); i = (n - 1) % 44; sd = "LBRT"[(n - 1) // 44]
    s = -10.75 + 0.5 * i if sd in "LB" else 10.75 - 0.5 * i
    return sd, i, s
def P(sd, r, s):                                         # local point at distance r from the centre (normal) and lateral s
    return {"L": (-r, s), "B": (s, r), "R": (r, s), "T": (s, -r)}[sd]
pins = kc.PARTS[U]["pins"]

def plan():
    """-> (fanout list [(pin, net, side, s, row)], fanin vias [(net, side, s_via, [pins])])"""
    out, fin = [], []
    for sd in "LBRT":
        run = []
        seq = sorted((p for p in pins if side(p)[0] == sd), key=lambda p: side(p)[1])
        for p in seq + [None]:
            n = pins.get(p) if p else None
            if p and n and (n in PLANE or n in INWARD): run.append(p); continue
            if run:                                       # close the run: one via per group of same-net neighbours, 1.0 mm apart
                grp = []
                for q in run:
                    if grp and pins[grp[-1][-1]] == pins[q]: grp[-1].append(q)
                    else: grp.append([q])
                c = sum(side(q)[2] for q in run) / len(run); m = len(grp)
                dirn = 1 if side(run[-1])[2] > side(run[0])[2] else -1
                for k, g in enumerate(grp): fin.append((pins[g[0]], sd, c + dirn * (k - (m - 1) / 2) * 1.0, g))
                run = []
            if p and n: out.append((p, n, sd, side(p)[2], 1 if side(p)[1] % 2 == 0 else 2))
    return out, fin

# back-side parts: decoupling next to each +3V3 via, VCAP, VDDA filter, crystal; small placer inside the area enclosed by the inward vias
import json, os
FPS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fpsizes.json")))
LIM = 10.1                                               # parts stay inside +-10.1 mm (inward vias sit at 10.9 mm, radius 0.3)
def place(b, ox, oy):
    fps = {U: kc.place(b, U, ox, oy, 0, "F")}
    out, fin = plan(); used = []
    def best(ref, targets, near, span=24):
        g = FPS[kc.PARTS[ref]["fp"]]["rot"]; bestc = None
        for rot in (0, 90, 180, 270):
            r = g[str(rot)]
            for ix in range(-span, span + 1):
                for iy in range(-span, span + 1):
                    x, y = near[0] + ix * 0.25, near[1] + iy * 0.25
                    box = (x + r["x0"], y + r["y0"], x + r["x1"], y + r["y1"])
                    if box[0] < -LIM or box[2] > LIM or box[1] < -LIM or box[3] > LIM: continue
                    if any(box[0] < q[2] + 0.2 and q[0] < box[2] + 0.2 and box[1] < q[3] + 0.2 and q[1] < box[3] + 0.2 for q in used): continue
                    c = sum(w * math.dist((x + r["pads"][pd][0], y + r["pads"][pd][1]), t) for pd, (t, w) in targets.items())
                    if bestc is None or c < bestc[0]: bestc = (c, x, y, rot, box)
        if bestc is None and span < 80: return best(ref, targets, (0, 0), 80)     # nothing near the target: search the whole area
        assert bestc, f"no room for {ref}"
        _, x, y, rot, box = bestc; used.append(box); fps[ref] = kc.place(b, ref, ox + x, oy + y, rot, "B")
    vpos = lambda v: P(v[1], RIN, v[2])
    def gnd_near(v):
        gs = [w for w in fin if w[0] == "GND"]; return vpos(min(gs, key=lambda w: math.dist(vpos(w), vpos(v))))
    caps = ["C74", "C75", "C76", "C77", "C78", "C79", "C80", "C81", "C82", "C83", "C84", "C85", "C86", "C87", "C89", "C90"]
    vc = {v[0]: v for v in fin if v[0] in ("VCAP1", "VCAP2", "VDDA", "OSC_IN", "OSC_OUT")}
    order = [("Y1", {"1": (vpos(vc["OSC_IN"]), 1), "3": (vpos(vc["OSC_OUT"]), 1)})]
    order += [("C91", {"1": (vpos(vc["VCAP1"]), 2), "2": (gnd_near(vc["VCAP1"]), 1)}), ("C92", {"1": (vpos(vc["VCAP2"]), 2), "2": (gnd_near(vc["VCAP2"]), 1)})]
    order += [(c, {"1": (vpos(v), 2), "2": (gnd_near(v), 1)}) for v, c in zip([v for v in fin if v[0] == "+3V3"], caps)]
    order += [("C94", {"1": (vpos(vc["VDDA"]), 2), "2": (gnd_near(vc["VDDA"]), 1)}), ("C95", {"1": (vpos(vc["VDDA"]), 1)}),
              ("C93", {"1": (vpos(vc["VDDA"]), 1)}), ("FB1", {"2": (vpos(vc["VDDA"]), 1)})]
    for ref, tg in order: best(ref, tg, next(iter(tg.values()))[0])
    y1 = fps["Y1"]
    pad = lambda f, n: next(((kc.MM(q.GetPosition().x) - ox, kc.MM(q.GetPosition().y) - oy) for q in f.Pads() if q.GetNumber() == n))
    best("C96", {"1": (pad(y1, "1"), 1)}, pad(y1, "1")); best("C97", {"1": (pad(y1, "3"), 1)}, pad(y1, "3"))
    best("C88", {"1": ((0, 0), 1)}, (0, 0))
    sd, _, s = side("31"); x, y = P(sd, 18.4, s); fps["C98"] = kc.place(b, "C98", ox + x, oy + y, 90, "B")   # NRST, just outside the ring
    return fps

def copper(b, ox, oy):
    out, fin = plan(); n_out = n_in = 0
    T = lambda n, layer, pts, w: kc.track(b, n, layer, [(ox + x, oy + y) for x, y in pts], w)
    for p, n, sd, s, row in out:
        r = R1 if row == 1 else R2
        T(n, "F", [P(sd, PADC, s), P(sd, r, s)], 0.15); kc.via(b, n, *map(sum, zip((ox, oy), P(sd, r, s))), 0.5)
        T(n, "In2" if row == 1 else "In3", [P(sd, r, s), P(sd, RESC, s)], 0.15); n_out += 1
    for net, sd, sv, g in fin:
        for q in g: T(net, "F", [P(sd, PADC, side(q)[2]), P(sd, PADI - 0.2, side(q)[2]), P(sd, RIN, sv)], 0.25)
        kc.via(b, net, *map(sum, zip((ox, oy), P(sd, RIN, sv))), 0.6 if net in PLANE else 0.5); n_in += 1
    return n_out, n_in, fin
