"""Automatic placement, all parts on the top side.

1. Each schematic cluster (an IC or connector with the parts drawn on its lanes and its decoupling) becomes a tile:
   the anchor at the centre, every other part as close as possible to the pad it connects to.
2. Clusters on the same sheet joined by a small local net are merged first, so a connector sits with its input network.
3. Tiles are packed into board regions by function (floorplan below). The ten driver sheets get identical columns.
4. Horizontal edge connectors (USB, HDMI, microSD) are fixed on the right edge, facing out. The CM5 connector pair is fixed
   from the Raspberry Pi mechanical drawing.
Output: hw/pcb/placement.json  {ref: [x_mm, y_mm, rotation_deg]}.   Run: python3 -I hw/pcb/place.py
"""
import json, math, os, sys, collections
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
parts = {p["ref"]: p for p in json.load(open(f"{ROOT}/mainboard/partlist.json")) if p["fp"]}
fps = json.load(open(f"{ROOT}/pcb/fpsizes.json"))
clusters = json.load(open(f"{ROOT}/mainboard/clusters.json"))
nets = collections.defaultdict(list)
for r, p in parts.items():
    for pin, n in p["pins"].items():
        if n: nets[n].append((r, pin))
def is_rail(n): return n == "GND" or n.startswith("+") or n in ("VMOT", "VDDA", "CM5_3V3")
GAP = 0.5   # was 0.15: parts packed courtyard-to-courtyard on both sides left no room for vias (1/3 of pins could not escape)
_GAP_OLD = 0.15                                   # extra space between courtyards
MARGIN = 8.0                                 # board edge / mounting hole margin

def rot_pt(x, y, r):                         # KiCad footprint rotation (counter-clockwise on screen, y down)
    c, s = round(math.cos(math.radians(r))), round(math.sin(math.radians(r)))
    return (x * c + y * s, -x * s + y * c)
_t = fps["Connector_Hirose_DF40:Hirose_DF40C-100DS-0.4V_2x50_P0.4mm"]["rot"]
assert all(abs(a - b) < 1e-3 for a, b in zip(rot_pt(*_t["0"]["pads"]["1"], 90), _t["90"]["pads"]["1"])), "rotation convention mismatch"

def box(ref, x, y, r):
    b = fps[parts[ref]["fp"]]["rot"][str(r % 360)]; return (x + b["x0"], y + b["y0"], x + b["x1"], y + b["y1"])
def pad(ref, pin, x, y, r):
    p = fps[parts[ref]["fp"]]["rot"][str(r % 360)]["pads"].get(pin)
    return (x + p[0], y + p[1]) if p else (x, y)
def hit(a, b): return a[0] < b[2] + GAP and b[0] < a[2] + GAP and a[1] < b[3] + GAP and b[1] < a[3] + GAP

OFFS = sorted(((dx * 0.5, dy * 0.5) for dx in range(-90, 91) for dy in range(-90, 91)), key=lambda o: o[0] ** 2 + o[1] ** 2)

BOTTOM_FP = ("R_0603", "C_0603", "R_0805", "C_0805")       # small passives go on the bottom side, under and around their IC
def side(ref): return "B" if parts[ref]["fp"].split(":")[1].startswith(BOTTOM_FP) else "T"
def sides(ref): return "TB" if fps[parts[ref]["fp"]]["th"] else side(ref)      # through-hole parts occupy both sides

class Tile:
    def __init__(self, name): self.name, self.pos, self.rects, self.served = name, {}, {"T": [], "B": []}, collections.Counter()
    def add(self, ref, x, y, r):
        self.pos[ref] = (x, y, r)
        for sd in sides(ref): self.rects[sd].append(box(ref, x, y, r))
    def target(self, ref):
        best = None
        for pin, n in parts[ref]["pins"].items():
            if not n or n == "GND": continue
            cand = [(r2, p2) for (r2, p2) in nets[n] if r2 in self.pos and r2 != ref]
            if not cand: continue
            if is_rail(n):                    # decoupling: spread over the anchor's pads on this rail
                r2, p2 = min(cand, key=lambda c: self.served[c]); score = 2
            else: r2, p2 = cand[0]; score = 0 if len(nets[n]) <= 4 else 1
            if best is None or score < best[0]: best = (score, r2, p2, pin)
        if best is None: return None, None
        _, r2, p2, pin = best; self.served[(r2, p2)] += 1
        return pad(r2, p2, *self.pos[r2]), pin
    def place(self, ref):
        if not self.pos: self.add(ref, 0.0, 0.0, 0); return
        tgt, pin = self.target(ref)
        if tgt is None:
            x0 = max(r[2] for sd in "TB" for r in self.rects[sd]); tgt = (x0 + 2, 0.0)
        mine = [q for sd in sides(ref) for q in self.rects[sd]]
        best = None; bb = self.bbox(); hp0 = (bb[2] - bb[0]) + (bb[3] - bb[1])
        for r in (0, 90, 180, 270):
            off = fps[parts[ref]["fp"]]["rot"][str(r)]["pads"].get(pin, [0, 0]) if pin else [0, 0]
            found = 0
            for dx, dy in OFFS:
                x, y = round((tgt[0] + dx - off[0]) * 4) / 4, round((tgt[1] + dy - off[1]) * 4) / 4   # the connecting pad aims at the target
                b = box(ref, x, y, r)
                if not any(hit(b, q) for q in mine):
                    grow = (max(bb[2], b[2]) - min(bb[0], b[0])) + (max(bb[3], b[3]) - min(bb[1], b[1])) - hp0
                    score = math.sqrt(dx * dx + dy * dy) + 1.2 * grow          # stay near the pad, but keep the tile compact
                    if best is None or score < best[0]: best = (score, x, y, r)
                    found += 1
                    if found >= 80: break
        _, x, y, r = best; self.add(ref, x, y, r)
    def bbox(self):
        rs = self.rects["T"] + self.rects["B"]
        return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))
    def rotated(self, R):
        t = Tile(self.name)
        for ref, (x, y, r) in self.pos.items(): nx, ny = rot_pt(x, y, R); t.add(ref, nx, ny, (r + R) % 360)
        return t
    def size(self):
        b = self.bbox(); return b[2] - b[0], b[3] - b[1]

def area(ref):
    b = fps[parts[ref]["fp"]]; return (b["x1"] - b["x0"]) * (b["y1"] - b["y0"])
EDGE_FP = ("USB_A_", "USB_C_", "HDMI_A", "microSD")
is_edge = lambda r: any(k in parts[r]["fp"] for k in EDGE_FP)
is_cm5 = lambda r: parts[r]["lib"].startswith("mainboard:CM5_")

# ---- merge clusters on the same sheet joined by a small local net ------------------------------------
cl = [dict(c, members=[m for m in c["members"] if m in parts and not is_edge(m) and not is_cm5(m)]) for c in clusters]
cl = [c for c in cl if c["members"]]
where = {m: i for i, c in enumerate(cl) for m in c["members"]}
par = list(range(len(cl)))
def find(i):
    while par[i] != i: par[i] = par[par[i]]; i = par[i]
    return i
for n, pins in nets.items():
    if is_rail(n) or len(pins) > 5: continue
    idx = {find(where[r]) for r, _ in pins if r in where}
    sheets = {cl[i]["sheet"] for i in idx}
    if len(idx) > 1 and len(sheets) == 1 and not next(iter(sheets)).startswith("drv") :
        a = min(idx)
        for i in idx: par[i] = a
groups = collections.OrderedDict()
for i, c in enumerate(cl): groups.setdefault(find(i), []).append(c)
tiles = collections.defaultdict(list)          # sheet -> [Tile]
for g in groups.values():
    members = [m for c in g for m in c["members"]]
    anchor = max(members, key=area)
    t = Tile(g[0]["name"]); t.place(anchor)
    todo = [m for m in members if m != anchor]
    while todo:                                 # place parts that already have a placed neighbour first
        nxt = next((m for m in todo if any(n and not is_rail(n) and any(r2 in t.pos for r2, _ in nets[n]) for n in parts[m]["pins"].values())), todo[0])
        todo.remove(nxt); t.place(nxt)
    tiles[g[0]["sheet"]].append(t)

# ---- floorplan -------------------------------------------------------------------------------------
def pack(tl, x0, y0, w, h, order_key=None, try_rot=True, fixed=(), bottom=None):
    """Bottom-left fill of tiles into the box (top rows first). Returns (placements, used_height, overflow list)."""
    out = {}; placed = list(fixed); over = []; used = 0.0
    for t in sorted(tl, key=order_key or (lambda t: -t.size()[0] * t.size()[1])):
        best = None
        for R in ((0, 90) if try_rot else (0,)):
            tt = t if R == 0 else t.rotated(90); tw, th = tt.size()
            if tw > w + 1e-6: continue
            up = bool(bottom and bottom(t))                  # these tiles fill from the bottom of the box upwards
            yy = (y0 + h - th) if up else y0
            better = lambda y: best is None or (y > best[0] if up else y < best[0])
            while y0 - 1e-6 <= yy and yy + th <= y0 + h + 1e-6 and better(yy):
                xx = x0; found = False
                while xx + tw <= x0 + w + 1e-6:
                    r = (xx, yy, xx + tw, yy + th)
                    if not any(hit(r, q) for q in placed): found = True; break
                    xx += 1.0
                if found:
                    if better(yy): best = (yy, xx, tt)
                    break
                yy += -1.0 if up else 1.0
        if best is None:
            over.append((t.name, round(t.size()[0], 1), round(t.size()[1], 1))); continue
        yy, xx, tt = best; b = tt.bbox(); ox, oy = xx - b[0], yy - b[1]
        for ref, (x, y, r) in tt.pos.items(): out[ref] = [round(x + ox, 3), round(y + oy, 3), r, side(ref)]
        placed.append((xx, yy, xx + tt.size()[0], yy + tt.size()[1])); used = max(used, yy + tt.size()[1] - y0)
    return out, used, over

def plan(W, H, DRV_H):
    place = {}; report = []
    top_h = H - DRV_H - 2 * MARGIN - 2.0
    # right-edge connectors, facing +x (opening = far side of the courtyard from the pads)
    ey = MARGIN + 2
    edge_w = 0.0
    for ref in sorted(r for r in parts if is_edge(r)):
        best = None
        for r in (0, 90, 180, 270):
            f = fps[parts[ref]["fp"]]["rot"][str(r)]; px = sum(p[0] for p in f["pads"].values()) / len(f["pads"])
            cxm = (f["x0"] + f["x1"]) / 2
            if best is None or (cxm - px) > best[0]: best = (cxm - px, r, f)
        _, r, f = best
        x = W - f["x1"] + (2.0 if "USB_A" in parts[ref]["fp"] or "HDMI" in parts[ref]["fp"] else -0.6 if "microSD" in parts[ref]["fp"] else 0.5)   # shell overhangs the edge slightly
        y = ey - f["y0"]; place[ref] = [round(x, 3), round(y, 3), r, "T"]; ey += (f["y1"] - f["y0"]) + 1.5; edge_w = max(edge_w, f["x1"] - f["x0"])
    # CM5: connector pair from the Raspberry Pi drawing (module 55 x 40 seen from above; connector centre 21.5 mm from the left edge,
    # 3 mm from the top and bottom edges; pin 1 / pin 101 at the right end, odd pins on the upper row -> footprint rotation 180)
    cols = [("power", ["power", "drvpwr"]), ("safety", ["safety"]), ("fans", ["fans"]), ("mcu", ["mcu"]), ("temps", ["temps"]),   # temps beside the MCU, away from heater/fan PWM
            ("inputs", ["inputs"]), ("can", ["can", "misc"]), ("cm5", ["cm5", "usb"])]
    need = {}; PWR_K = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
    for name, sheets in cols:
        a = sum((t.size()[0] + 0.6) * (t.size()[1] + 0.6) for s in sheets for t in tiles[s]) + 150
        w_min = max([min(t.size()) for s in sheets for t in tiles[s]] + [0]) + 1.0
        if name == "cm5": a += 57 * 42
        if name == "power": a *= PWR_K                         # large tiles (D2PAK, radial caps) pack loosely
        if name == "cm5": w_min = max(w_min, 58.0)             # the 55 mm module must sit fully inside its column
        need[name] = (a, w_min)
    avail_w = W - 2 * MARGIN - edge_w - 2.0
    tot = sum(a for a, _ in need.values()); x = MARGIN
    lo, hi = 0.0, 2.0                                       # scale the proportional widths so that, with minimum widths applied, they sum to the available width
    for _ in range(50):
        k = (lo + hi) / 2
        if sum(max(k * avail_w * a / tot, m) for a, m in need.values()) > avail_w: hi = k
        else: lo = k
    for name, sheets in cols:
        w = max(lo * avail_w * need[name][0] / tot, need[name][1])
        tl = [t for s in sheets for t in tiles[s]]
        y0 = MARGIN
        if name == "cm5":
            mx, my = x + 1, MARGIN + 1
            ja = next(r for r in parts if parts[r]["lib"] == "mainboard:CM5_A"); jb = next(r for r in parts if parts[r]["lib"] == "mainboard:CM5_B")
            place[ja] = [round(mx + 21.5, 3), round(my + 3.0, 3), 180, "T"]; place[jb] = [round(mx + 21.5, 3), round(my + 37.0, 3), 180, "T"]
            place["_cm5_module"] = [mx, my, 55.0, 40.0]; y0 = my + 42
        has_conn = lambda t: any(fps[parts[r]["fp"]]["th"] and r.startswith("J") for r in t.pos)
        has_vmot = lambda t: any(n and n.startswith("VMOT") for r in t.pos for n in parts[r]["pins"].values())   # motor-supply parts go next to the driver band
        got, used, over = pack(tl, x, y0, w - 0.6, MARGIN + top_h - y0, order_key=lambda t: (has_vmot(t), not has_conn(t), -t.size()[0] * t.size()[1]), bottom=has_vmot)
        place.update(got); report.append((name, round(w, 1), round(used, 1), round(MARGIN + top_h - y0, 1), over))
        x += w
    # drivers: ten identical columns along the bottom edge
    dw = (W - 2 * MARGIN) / 10; dy0 = H - MARGIN - DRV_H
    for n in range(1, 11):
        tl = tiles[f"drv{n}"]
        conn = next(t for t in tl if any(r.startswith("J") for r in t.pos)); rest = [t for t in tl if t is not conn]
        ct = conn if conn.size()[0] <= dw else conn.rotated(90)
        ch = ct.size()[1]
        got, used, over = pack(rest, MARGIN + (n - 1) * dw, dy0, dw - 0.6, DRV_H - ch - 1.0)
        place.update(got)
        b = ct.bbox(); ox = MARGIN + (n - 1) * dw + (dw - ct.size()[0]) / 2 - b[0]; oy = H - MARGIN - ch - b[1]
        for ref, (px, py, r) in ct.pos.items(): place[ref] = [round(px + ox, 3), round(py + oy, 3), r, side(ref)]
        if n == 1: report.append((f"drv (x10, column {dw:.1f} wide)", round(dw, 1), round(used, 1), round(DRV_H - ch - 1.0, 1), over))
    return place, report

if __name__ == "__main__":
    W, H, DRV_H = (float(v) for v in (sys.argv[1:4] if len(sys.argv) > 3 else (280, 190, 70)))
    place, report = plan(W, H, DRV_H)
    bad = False
    for name, w, used, avail, over in report:
        flag = "" if used <= avail and not over else "   <-- OVERFLOW"
        bad |= bool(flag); print(f"{name:32} width {w:6.1f}  height used {used:6.1f} of {avail:6.1f}{flag} {over[:3] if over else ''}")
    missing = [r for r in parts if r not in place]
    print("board", W, "x", H, "| parts placed", len([k for k in place if not k.startswith('_')]), "of", len(parts), "| unplaced:", missing[:8])
    json.dump({"board": [W, H], "margin": MARGIN, "place": place}, open(f"{ROOT}/pcb/placement.json", "w"), indent=0)
    sys.exit(1 if bad or missing else 0)
