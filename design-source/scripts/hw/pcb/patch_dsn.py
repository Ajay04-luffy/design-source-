"""Put the project's net classes, via sizes and non-overlapping plane outlines into the exported Specctra file.
(KiCad's headless export only writes its default class.)  usage: patch_dsn.py in.dsn out.dsn"""
import re, sys, json, os, fnmatch
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
t = open(sys.argv[1]).read()
VL = re.search(r"Via\[0-(\d+)\]", t).group(1)             # last copper layer index in via names (5 for 6 layers, 7 for 8)
pro = json.load(open(f"{ROOT}/mainboard/mainboard.kicad_pro")); pats = pro["net_settings"]["netclass_patterns"]
CL = {"Default": (150, 150, "Via[0-" + VL + "]_500:250_um"), "Analog": (150, 200, "Via[0-" + VL + "]_500:250_um"), "Power": (400, 150, "Via[0-" + VL + "]_600:300_um"), "HighCurrent": (800, 150, "Via[0-" + VL + "]_800:400_um")}
order = ["Default", "Analog", "Power", "HighCurrent"]
def cls(n):
    if any(p["netclass"] == "Analog" and fnmatch.fnmatchcase(n, p["pattern"]) for p in pats): return "Analog"   # sense lines also match VIN_*
    b = 0
    for p in pats:
        if fnmatch.fnmatchcase(n, p["pattern"]): b = max(b, order.index(p["netclass"]))
    return order[b]
# nets, as written by KiCad (quoted when needed)
i = t.index("(class kicad_default"); j = t.index("(wiring", i)      # a re-export of a routed board has one block per KiCad class
names = [n for blk in re.findall(r'\(class (?:"[^"]*"|\S+)\s+(.*?)\(circuit', t[i:j], re.S) for n in re.findall(r'"[^"]*"|\S+', blk)]
# A wide track cannot enter a fine-pitch pad without breaking clearance to its neighbours, and the router does not neck down:
# cap each net's width by the finest-pitch footprint it touches (0.5 mm pitch -> 0.3 mm, 0.65 -> 0.5 mm). High-current paths get pours afterwards.
import math
fs = json.load(open(f"{ROOT}/pcb/fpsizes.json")); pitch = {}
for k, f in fs.items():
    pts = sorted(set(map(tuple, f["pads"].values())))
    pitch[k] = min([math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:i + 40]] or [9])
netp = {}
for p in json.load(open(f"{ROOT}/mainboard/partlist.json")):
    for n in p["pins"].values():
        if n and p["fp"] in pitch: netp[n] = min(netp.get(n, 9), pitch[p["fp"]])
def wcap(n): return 300 if netp.get(n, 9) < 0.55 else 500 if netp.get(n, 9) < 0.7 else 10**6
groups = {}
for n in names:
    c = cls(n.strip('"')); w = min(CL[c][0], wcap(n.strip('"')))
    groups.setdefault((c, w), []).append(n)
end = j; k = t.rindex(")", 0, end)                 # closing paren of (network
k = t.rindex(")", 0, k)                                                 # closing paren of the class
new = ""
for (c, w) in sorted(groups, key=lambda k: (order.index(k[0]), k[1])):
    _, clr, via = CL[c]
    if c == "HighCurrent" and w <= 500: via = CL["Power"][2]      # 0.6/0.3 mm via fits beside fine-pitch pins; extra vias are added with the pours
    g = groups[(c, w)]; body = "\n      ".join(" ".join(g[a:a + 8]) for a in range(0, len(g), 8))
    new += f'    (class {"kicad_default" if c == "Default" else c if w == CL[c][0] else f"{c}_{w}"} {body}\n      (circuit\n        (use_via "{via}")\n      )\n      (rule\n        (width {w})\n        (clearance {clr})\n      )\n    )\n'
t = t[:i - 4] + new + "  )\n  " + t[end:]
# vias
pad = re.search(r'    \(padstack "Via\[0-\d+\]_600:300_um".*?\n    \)\n', t, re.S).group(0)
extra = "".join(pad.replace("600:300", f"{d}:{h}").replace(" 600)", f" {d})") for d, h in ((500, 250), (800, 400)))
t = t.replace(pad, pad + extra)
t = t.replace('    (via "Via[0-" + VL + "]_600:300_um")\n    (rule\n      (width 200)\n      (clearance 200)', '    (via "Via[0-" + VL + "]_500:250_um" "Via[0-" + VL + "]_600:300_um" "Via[0-" + VL + "]_800:400_um")\n    (rule\n      (width 150)\n      (clearance 150)')
open(sys.argv[2], "w").write(t)
print({f"{c}/{w}": len(g) for (c, w), g in groups.items()})
