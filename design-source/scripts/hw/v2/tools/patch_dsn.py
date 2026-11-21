"""Rewrite the net classes of a KiCad-exported Specctra file for Freerouting.  usage: patch_dsn.py in.dsn out.dsn board.kicad_pro [maxw_um]
- classes from the board's own .kicad_pro patterns (Default / Analog / Power / HighCurrent)
- router width capped by the finest-pitch footprint a net touches (0.5 mm pitch -> 0.25 mm, 0.65 mm -> 0.4 mm) and by maxw_um:
  high-current copper is drawn by script before routing, so the router only makes small connections
- vias: 0.5/0.3 mm for signals, 0.6/0.3 mm for Power and HighCurrent (no 0.8 mm vias)."""
import re, sys, json, os, fnmatch, math
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
t = open(sys.argv[1]).read(); pats = json.load(open(sys.argv[3]))["net_settings"]["netclass_patterns"]
MAXW = int(sys.argv[4]) if len(sys.argv) > 4 else 10 ** 6
VL = re.search(r"Via\[0-(\d+)\]", t).group(1); V5, V6 = f"Via[0-{VL}]_500:300_um", f"Via[0-{VL}]_600:300_um"
CL = {"Default": (150, 150, V5), "Analog": (150, 200, V5), "Power": (400, 150, V6), "HighCurrent": (800, 200, V6)}
order = ["Default", "Analog", "Power", "HighCurrent"]
def cls(n):
    if any(p["netclass"] == "Analog" and fnmatch.fnmatchcase(n, p["pattern"]) for p in pats): return "Analog"
    b = 0
    for p in pats:
        if fnmatch.fnmatchcase(n, p["pattern"]): b = max(b, order.index(p["netclass"]))
    return order[b]
fs = json.load(open(f"{ROOT}/v2/tools/fpsizes.json")); pitch = {}
for k, f in fs.items():
    pts = sorted(set(map(tuple, f["pads"].values())))
    pitch[k] = min([math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:i + 40]] or [9])
netp = {}
for p in json.load(open(f"{ROOT}/mainboard/partlist.json")):
    for n in p["pins"].values():
        if n and p["fp"] in pitch: netp[n] = min(netp.get(n, 9), pitch[p["fp"]])
GATE = re.compile(r"^M\d+_(G?[HL][AB][12]|C[AB][12])$")
def wcap(n): return 250 if netp.get(n, 9) < 0.55 else 400 if netp.get(n, 9) < 0.7 else 10 ** 6
i = t.index("(class "); j = t.index("(wiring", i)
names = [n for blk in re.findall(r'\(class (?:"[^"]*"|\S+)\s+(.*?)\(circuit', t[i:j], re.S) for n in re.findall(r'"[^"]*"|\S+', blk)]
groups = {}
for n in names:
    c = cls(n.strip('"')); w = min(CL[c][0], wcap(n.strip('"')), MAXW)
    if GATE.search(n.strip('"')): w = min(300, wcap(n.strip('"')))      # MOSFET gate and bootstrap paths: low inductance
    groups.setdefault((c, w), []).append(n)
k = t.rindex(")", 0, j); k = t.rindex(")", 0, k)            # closing paren of the last class, then of (network
new = ""
for (c, w) in sorted(groups, key=lambda q: (order.index(q[0]), q[1])):
    _, clr, via = CL[c]; g = groups[(c, w)]; body = "\n      ".join(" ".join(g[a:a + 8]) for a in range(0, len(g), 8))
    new += f'    (class {c}_{w} {body}\n      (circuit\n        (use_via "{via}")\n      )\n      (rule\n        (width {w})\n        (clearance {clr})\n      )\n    )\n'
t = t[:i] + new.lstrip() + "  )\n  " + t[j:]
t = re.sub(r'\(via "Via\[0-\d+\]_[^)]*\)\n(\s+)\(rule', f'(via "{V5}" "{V6}")\n\\1(rule', t, count=1)
if len(sys.argv) > 5:                                           # router-only keep-outs (polygons in board mm)
    ko = ""
    for k in json.load(open(sys.argv[5])):
        poly, lay = (k, None) if isinstance(k, list) else (k["pts"], k["layer"])
        pts = " ".join(f"{x * 1000:.0f} {-y * 1000:.0f}" for x, y in list(poly) + list(poly[:1]))
        ko += f'    (via_keepout "" (polygon signal 0 {pts}))\n'
        if lay: ko += f'    (keepout "" (polygon {lay} 0 {pts}))\n'          # no other tracks through a copper area on its layer
    i = t.index("    (boundary"); t = t[:i] + ko + t[i:]
PAIRS = re.compile(r"^(CAM_D\d|DSI_D\d|DSI_C|HDMI_D\d|HDMI_CK)[PN]$|^(CM5_OTG|CM5_USB|HUB1|USBA\d|USBC|USBX|USB_MCU)_D[PM]$|^CAN[HL]$")
if "pairs" in sys.argv[6:]:                                     # stage 1: only the fast pairs, on the outer layers (next to the ground planes)
    def keep_net(m):
        nm = m.group(1).strip('"'); return m.group(0) if PAIRS.match(nm) else ""
    t = re.sub(r'    \(net ("[^"]*"|\S+)\n      \(pins[^)]*\)\n    \)\n', keep_net, t)
    t = re.sub(r'(\(class \S+ )([^(]*)', lambda m: m.group(1) + " ".join(n for n in m.group(2).split() if PAIRS.match(n.strip('"'))) + "\n      ", t)
    t = t.replace("(circuit\n", "(circuit\n        (use_layer F.Cu B.Cu)\n")
open(sys.argv[2], "w").write(t)
print({f"{c}/{w}": len(g) for (c, w), g in groups.items()})
