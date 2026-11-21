"""Tile placer (from rev A hw/pcb/place.py, plain python): a tile is a group of parts placed around an anchor, each part as close as
possible to the pad it connects to. v2 changes: 1.0 mm gap between courtyards (0.5 in rev A), a 2.5 mm keep-out ring around fine-pitch
chips (nothing else inside, on either side), 2.0 mm gap around high-current parts, fixed (template) parts can be pre-added."""
import json, math, os, collections
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # .../hw
parts = {p["ref"]: p for p in json.load(open(f"{ROOT}/mainboard/partlist.json")) if p["fp"]}
fps = json.load(open(f"{ROOT}/v2/tools/fpsizes.json"))
for _k, _f in fps.items():                                       # project beeper footprint: its courtyard is a line (library error); body is 12 mm round
    if "BUZ-TH_BD12.0" in _k:
        for _r in [_f] + list(_f["rot"].values()): _r.update(x0=-6.3, y0=-6.3, x1=6.3, y1=6.3)
nets = collections.defaultdict(list)
for r, p in parts.items():
    for pin, n in p["pins"].items():
        if n: nets[n].append((r, pin))
def is_rail(n): return n == "GND" or n.startswith("+") or n in ("VMOT", "VDDA", "CM5_3V3")
GAP = 1.0
FINE = ("QFN-", "MSOP-", "TSSOP-", "LQFP-", "VSSOP")     # 0.5-0.65 mm pitch: 2.5 mm clear ring
HCFP = ("TO-263", "SO-8FL", "TDSON", "R_2512", "PowerDI", "FXL1040", "SRN8040", "CP_Radial", "D_SMC", "Fuse", "KF128", "Micro-Fit")
def ring(ref):
    f = parts[ref]["fp"]; return 2.5 if any(k in f for k in FINE) else 0.0
def hc(ref): return any(k in parts[ref]["fp"] for k in HCFP)
def rot_pt(x, y, r):
    c, s = round(math.cos(math.radians(r))), round(math.sin(math.radians(r)))
    return (x * c + y * s, -x * s + y * c)
def box(ref, x, y, r):
    b = fps[parts[ref]["fp"]]["rot"][str(r % 360)]; return (x + b["x0"], y + b["y0"], x + b["x1"], y + b["y1"])
def pad(ref, pin, x, y, r):
    p = fps[parts[ref]["fp"]]["rot"][str(r % 360)]["pads"].get(pin)
    return (x + p[0], y + p[1]) if p else (x, y)
def grow(b, g): return (b[0] - g, b[1] - g, b[2] + g, b[3] + g)
def hit(a, b, g=GAP): return a[0] < b[2] + g and b[0] < a[2] + g and a[1] < b[3] + g and b[1] < a[3] + g
OFFS = sorted(((dx * 0.5, dy * 0.5) for dx in range(-60, 61) for dy in range(-60, 61)), key=lambda o: o[0] ** 2 + o[1] ** 2)
BOTTOM_FP = ("R_0603", "C_0603", "R_0805", "C_0805")
def side(ref): return "B" if parts[ref]["fp"].split(":")[1].startswith(BOTTOM_FP) else "T"
def sides(ref): return "TB" if fps[parts[ref]["fp"]]["th"] else side(ref)

class Tile:
    def __init__(self, name): self.name, self.pos, self.rects, self.served = name, {}, {"T": [], "B": []}, collections.Counter()
    def add(self, ref, x, y, r, sd=None):
        sd = sd or ("TB" if fps[parts[ref]["fp"]]["th"] else side(ref)); self.pos[ref] = (x, y, r, sd)
        rb = box(ref, x, y, r); g = ring(ref) + (1.0 if hc(ref) else 0.0)
        for s in ("TB" if ring(ref) else sd): self.rects[s].append(grow(rb, g))      # fine-pitch ring keeps both sides clear
    def target(self, ref):
        best = None
        for pin, n in parts[ref]["pins"].items():
            if not n or n == "GND": continue
            cand = [(r2, p2) for (r2, p2) in nets[n] if r2 in self.pos and r2 != ref]
            if not cand: continue
            if is_rail(n): r2, p2 = min(cand, key=lambda c: self.served[c]); score = 2
            else: r2, p2 = cand[0]; score = 0 if len(nets[n]) <= 4 else 1
            if best is None or score < best[0]: best = (score, r2, p2, pin)
        if best is None: return None, None
        _, r2, p2, pin = best; self.served[(r2, p2)] += 1
        x, y, r, _ = self.pos[r2]; return pad(r2, p2, x, y, r), pin
    def place(self, ref):
        if not self.pos: self.add(ref, 0.0, 0.0, 0); return
        tgt, pin = self.target(ref)
        if tgt is None:
            x0 = max(r[2] for sd in "TB" for r in self.rects[sd]); tgt = (x0 + 2, 0.0)
        sds = sides(ref); mine = [q for sd in sds for q in self.rects[sd]]; g = GAP + (1.0 if hc(ref) else 0.0) + ring(ref)
        best = None; bb = self.bbox(); hp0 = (bb[2] - bb[0]) + (bb[3] - bb[1])
        for r in (0, 90, 180, 270):
            off = fps[parts[ref]["fp"]]["rot"][str(r)]["pads"].get(pin, [0, 0]) if pin else [0, 0]
            found = 0
            for dx, dy in OFFS:
                x, y = round((tgt[0] + dx - off[0]) * 4) / 4, round((tgt[1] + dy - off[1]) * 4) / 4
                b = box(ref, x, y, r)
                if not any(hit(b, q, g) for q in mine):
                    grow_ = (max(bb[2], b[2]) - min(bb[0], b[0])) + (max(bb[3], b[3]) - min(bb[1], b[1])) - hp0
                    score = math.sqrt(dx * dx + dy * dy) + 1.2 * grow_
                    if best is None or score < best[0]: best = (score, x, y, r)
                    found += 1
                    if found >= 80: break
        _, x, y, r = best; self.add(ref, x, y, r, side(ref) if not fps[parts[ref]["fp"]]["th"] else "TB")
    def bbox(self):
        rs = self.rects["T"] + self.rects["B"]
        return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))
    def rotated(self, R):
        t = Tile(self.name)
        for ref, (x, y, r, sd) in self.pos.items(): nx, ny = rot_pt(x, y, R); t.add(ref, nx, ny, (r + R) % 360, sd)
        return t
    def size(self):
        b = self.bbox(); return b[2] - b[0], b[3] - b[1]
    def fill(self, members):
        """place the remaining members, those with an already placed neighbour first"""
        todo = [m for m in members if m not in self.pos]
        while todo:
            nxt = next((m for m in todo if any(n and not is_rail(n) and any(r2 in self.pos for r2, _ in nets[n]) for n in parts[m]["pins"].values())), todo[0])
            todo.remove(nxt); self.place(nxt)
        return self
