"""Pin / via budget for the fine-pitch chips (rulebook 5.1). Plain python: python3 -I hw/v2/tools/budget.py
For each chip: pins by kind (no-connect, ground, plane supply, local supply/decoupling, signal), the vias they need,
and whether those vias fit in a ring of the planned width around the pad rows (0.8 x 0.8 mm per via per signal layer)."""
import json, os, math, collections
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = {p["ref"]: p for p in json.load(open(f"{ROOT}/mainboard/partlist.json"))}
F = json.load(open(f"{ROOT}/v2/tools/fpsizes.json"))
nets = collections.defaultdict(list)
for r, p in P.items():
    for pin, n in p["pins"].items():
        if n: nets[n].append(r)
PLANE = {"GND", "+3V3", "VMOT", "+24V"}
CHIPS = {"U11": 2.5, "U14": 2.5, "U40": 2.5, "J57": 3.0, "J58": 3.0, "U38": 2.0, "U39": 2.0, "U2": 2.0, "U4": 2.0}   # planned clear ring (mm)
out = []
for ref, ring in CHIPS.items():
    p = P[ref]; f = F[p["fp"]]; k = collections.Counter(); seen = set()
    for pin, n in p["pins"].items():
        if n is None: k["nc"] += 1; continue
        if n == "GND": k["gnd"] += 1
        elif n in PLANE: k["plane"] += 1
        elif len(nets[n]) <= 3 and all(P[r]["ref"][0] in "CRL" for r in nets[n] if r != ref): k["local"] += 1   # decoupling / filter / strap parts
        else: k["signal"] += 1
    w, h = f["x1"] - f["x0"], f["y1"] - f["y0"]
    gnd_vias = 0 if "EP" in p["fp"] else k["gnd"]     # exposed-pad chips: ground pins tie straight to the pad (pad has its own vias)
    plane_vias = math.ceil(k["plane"] / 2)            # neighbouring supply pins share a via
    vias = k["signal"] + k["local"] + plane_vias + gnd_vias
    ring_area = (w + 2 * ring) * (h + 2 * ring) - w * h
    cap = int(ring_area / 0.64)
    out.append((ref, p["value"][:18], p["fp"].split(":")[1][:22], len(p["pins"]), dict(k), vias, round(ring_area), cap))
print(f"{'ref':5} {'part':18} {'pins':>4}  kinds                                         vias  ring mm2  via room  use")
for r in out:
    print(f"{r[0]:5} {r[1]:18} {r[3]:4}  {str(r[4]):46} {r[5]:4}  {r[6]:7}  {r[7]:7}  {100 * r[5] / max(1, r[7]):3.0f}%")
