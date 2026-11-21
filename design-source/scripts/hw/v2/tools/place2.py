"""Phase B1 floorplan and placement (plain python).  python3 -I place2.py  ->  hw/v2/placement.json
Fixed by script: ten stepper channels (chan.py) along the bottom edge; MCU cluster (mcu.py) in a reserved square above them;
power blocks (blocks.py) in the left column; USB/HDMI/microSD on the right edge; CM5 sockets from the module drawing (top right).
Everything else: rev-A tile placer (tiles.py: 1 mm gaps, 2.5 mm ring round fine-pitch chips) packed into the columns."""
import json, os, sys, math, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tiles, blocks
from tiles import parts, fps, Tile, nets, is_rail
W, H, M = 338.0, 220.0, 6.0
CW, CH, NCH = 32.0, 66.0, 10
BX0, BY0 = (W - NCH * CW) / 2, H - CH - 1.0                   # channel band origin
MCU = (196.0, BY0 - 26.0); MCU_HALF = 18.6                       # MCU centre and reserved half-size (escapes end at 16.4 mm)
PWR_X1 = 116.0                                                   # power column: x M..PWR_X1
drv = {r for p in parts.values() for r in [p["ref"]] if p["sheet"].startswith("drv") and p["sheet"] != "drvpwr"}
mcu_refs = {"U11", "FB1", "Y1"} | {f"C{i}" for i in range(74, 99)}
EDGE_FP = ("USB_A_", "USB_C_", "HDMI_A", "microSD")
is_edge = lambda r: any(k in parts[r]["fp"] for k in EDGE_FP)
is_cm5 = lambda r: parts[r]["lib"].startswith("mainboard:CM5_")
place = {}; copper = []; fixed = []                              # fixed = occupied rectangles (both sides) for the packer
def put_tile(t, ox, oy, name):
    for ref, (x, y, r, sd) in t.pos.items(): place[ref] = [round(ox + x, 3), round(oy + y, 3), r, "B" if sd == "B" else "T"]
    b = t.bbox(); fixed.append((ox + b[0], oy + b[1], ox + b[2], oy + b[3], name))
def put_block(name, ox, oy):
    t, cp = blocks.BLOCKS[name](); b = t.bbox(); ox -= b[0]; oy -= b[1]; put_tile(t, ox, oy, name)
    for op in cp:
        if op[0] == "zone": copper.append(["zone", op[1], op[2], [[round(ox + x, 3), round(oy + y, 3)] for x, y in op[3]]])
        elif op[0] == "track": copper.append(["track", op[1], op[2], [[round(ox + x, 3), round(oy + y, 3)] for x, y in op[3]], op[4]])
        else: copper.append(["via", op[1], round(ox + op[2], 3), round(oy + op[3], 3)])
    ORG[name] = (ox, oy); return t.bbox()[2] - t.bbox()[0], t.bbox()[3] - t.bbox()[1]
ORG = {}
def put_at(name, ox, oy):
    """place a block with its local origin at (ox, oy)"""
    t, _ = blocks.BLOCKS[name](); b = t.bbox(); return put_block(name, ox + b[0], oy + b[1])

# ---- fixed regions ------------------------------------------------------------------------------------------------------------
fixed.append((BX0 - 1, BY0 - 1.5, BX0 + NCH * CW + 1, H, "drivers"))
fixed.append((MCU[0] - MCU_HALF, MCU[1] - MCU_HALF, MCU[0] + MCU_HALF, MCU[1] + MCU_HALF, "mcu cluster"))
for x, y in ((4, 4), (W - 4, 4), (4, H - 4), (W - 4, H - 4)): fixed.append((x - 4, y - 4, x + 4, y + 4, "hole"))
# power column: VIN chain top-left, three 24 V bucks, 3.3 V buck, VMOT chain and the gate buck at the bottom (VMOT area)
w, h = put_block("VIN", M + 1, M + 1); y = M + 1 + h + 2
vx, vy0 = ORG["VIN"]                                             # heater switch right of the 24 V output, toolhead switch below it
HY = max(vy0 + 0.5, 26.6)                                       # heater terminals' bodies 1.2 mm from the top edge
put_at("HTR", vx + 86.0 + 10.0, HY)
yb0, yb1 = HY - 4.0, min(HY + 4.0, vy0 + 6.5)                   # bridge from the 24 V output area into the heater switch entry
copper.append(["zone", "+24V", "F", [[vx + 84.0, yb0], [vx + 89.0, yb0], [vx + 89.0, yb1], [vx + 84.0, yb1]]])
hx, hy = ORG["HTR"]; put_at("CANP", 125.0, hy + 26.0); R_HTR_X1 = max(f[2] for f in fixed if f[4] == "HTR")
w1, h1 = put_block("U7", M + 1, y); y += h1 + 2; ORG_U7_BOTTOM = y
# 5 V bucks and the 3.3 V buck sit beside their loads (compute module, USB, hub): below the CM5 module, fed from +24V by an In4 strip
put_block("U9", 262.0, 52.0); put_block("U8", 262.0, 70.0); put_block("U10", 262.0, 88.0)
vy = BY0 - 3 - 39.0
put_block("VMOT", M + 1, vy); put_block("U13", M + 2 + 50, vy - 17)
# CM5 module (55 x 40) top right, connectors from the Raspberry Pi drawing; edge connectors on the right edge
cmx, cmy = W - M - 2 - 55 - 12, M + 1
ja = next(r for r in parts if parts[r]["lib"] == "mainboard:CM5_A"); jb = next(r for r in parts if parts[r]["lib"] == "mainboard:CM5_B")
place[ja] = [round(cmx + 21.5, 3), round(cmy + 3.0, 3), 180, "T"]; place[jb] = [round(cmx + 21.5, 3), round(cmy + 37.0, 3), 180, "T"]
place["_cm5_module"] = [cmx, cmy, 55.0, 40.0]; fixed.append((cmx - 1, cmy - 1, cmx + 56, cmy + 41, "cm5"))
ey = M + 2; edge_w = 0.0
for ref in sorted(r for r in parts if is_edge(r)):
    best = None
    for r in (0, 90, 180, 270):
        f = fps[parts[ref]["fp"]]["rot"][str(r)]; px = sum(p[0] for p in f["pads"].values()) / len(f["pads"]); cxm = (f["x0"] + f["x1"]) / 2
        if best is None or (cxm - px) > best[0]: best = (cxm - px, r, f)
    _, r, f = best
    x = W - f["x1"] + (2.0 if "USB_A" in parts[ref]["fp"] or "HDMI" in parts[ref]["fp"] else -0.6 if "microSD" in parts[ref]["fp"] else 0.5)
    yy = ey - f["y0"]; place[ref] = [round(x, 3), round(yy, 3), r, "T"]; fixed.append((x + f["x0"] - 1.5, yy + f["y0"], W, yy + f["y1"], ref))
    ey += (f["y1"] - f["y0"]) + 2.0; edge_w = max(edge_w, f["x1"] - f["x0"])
    if ey > cmy + 41 and cmx + 56 > W - edge_w - 4: pass

# ---- remaining parts: rev-A cluster merge, then tiles -------------------------------------------------------------------------
taken = set(place) | drv | mcu_refs
clusters = json.load(open(f"{tiles.ROOT}/mainboard/clusters.json"))
cl = [dict(c, members=[m for m in c["members"] if m in parts and m not in taken and not is_edge(m) and not is_cm5(m)]) for c in clusters]
cl = [c for c in cl if c["members"]]
where = {m: i for i, c in enumerate(cl) for m in c["members"]}; par = list(range(len(cl)))
def find(i):
    while par[i] != i: par[i] = par[par[i]]; i = par[i]
    return i
for n, pins in nets.items():
    if is_rail(n) or len(pins) > 5: continue
    idx = {find(where[r]) for r, _ in pins if r in where}; sheets = {cl[i]["sheet"] for i in idx}
    if len(idx) > 1 and len(sheets) == 1:
        a = min(idx)
        for i in idx: par[i] = a
groups = collections.OrderedDict()
for i, c in enumerate(cl): groups.setdefault(find(i), []).append(c)
tl = collections.defaultdict(list)
for g in groups.values():
    members = [m for c in g for m in c["members"]]
    anchor = max(members, key=lambda r: (tiles.ring(r) > 0, (fps[parts[r]["fp"]]["x1"] - fps[parts[r]["fp"]]["x0"]) * (fps[parts[r]["fp"]]["y1"] - fps[parts[r]["fp"]]["y0"])))
    t = Tile(g[0]["name"]); t.place(anchor); t.fill(members); tl[g[0]["sheet"]].append(t)

def pack(tset, x0, y0, x1, y1, order_key):
    over = []
    for t in sorted(tset, key=order_key):
        best = None
        for R in (0, 90):
            tt = t if R == 0 else t.rotated(90); tw, th = tt.size()
            yy = y0
            while yy + th <= y1 and (best is None or yy < best[0]):
                xx = x0
                while xx + tw <= x1:
                    r = (xx, yy, xx + tw, yy + th)
                    if not any(tiles.hit(r, q[:4], 0.8) for q in fixed): break
                    xx += 1.0
                else: xx = None
                if xx is not None:
                    if best is None or yy < best[0] or (yy == best[0] and xx < best[1]): best = (yy, xx, tt)
                    break
                yy += 1.0
        if best is None: over.append((t.name, [round(v, 1) for v in t.size()])); continue
        yy, xx, tt = best; b = tt.bbox(); put_tile(tt, xx - b[0], yy - b[1], tt.name)
    return over
has_conn = lambda t: any(fps[parts[r]["fp"]]["th"] and r.startswith("J") for r in t.pos)
key = lambda t: (not has_conn(t), -t.size()[0] * t.size()[1])
cols = [("power", ["power", "drvpwr"], M, PWR_X1), ("safety", ["safety", "fans"], PWR_X1, 170), ("mcu", ["mcu"], 170, 222),
        ("io", ["temps", "inputs"], 222, 268), ("comms", ["can", "misc", "cm5", "usb"], 268, W - M)]
report = []
EDGE_J = {"J20", "J21", "J22", "J23", "J24", "J25", "J26", "J43", "J44", "J45", "J46", "J47", "J48"}
# the connectors alone go to the edge (body 1.2 mm from it, rotation 0 = wire entry / plug side up); the rest of each group is re-tiled
# and packed in its column as usual, joined later by routed copper (fan outputs by 1.2 mm high-current tracks)
ex = R_HTR_X1 + 2.0; on_edge = []
order = ["J20", "J21", "J22", "J23", "J24", "J25", "J26", "J43", "J44", "J45", "J46", "J47", "J48"]
for jr in order:
    f = fps[parts[jr]["fp"]]["rot"]["0"]; w_ = f["x1"] - f["x0"]
    if ex + w_ > 259.0: continue
    x_, y_ = ex - f["x0"], 1.2 - f["y0"]; place[jr] = [round(x_, 3), round(y_, 3), 0, "T"]
    fixed.append((ex - 0.5, 0.0, ex + w_ + 0.5, y_ + f["y1"] + 0.5, jr)); ex += w_ + 1.6; on_edge.append(jr)
placed_edge = []
for s_ in ("fans", "temps"):
    new = []
    for t in tl[s_]:
        js = [r for r in t.pos if r in on_edge]
        if not js: new.append(t); continue
        rest = [m for m in t.pos if m not in js]
        if rest:
            anchor = max(rest, key=lambda r: (tiles.ring(r) > 0, (fps[parts[r]["fp"]]["x1"] - fps[parts[r]["fp"]]["x0"]) * (fps[parts[r]["fp"]]["y1"] - fps[parts[r]["fp"]]["y0"])))
            n = Tile(t.name); n.place(anchor); n.fill(rest); n.near = js[0]; new.append(n)
    tl[s_] = new
NEAR = [t for s_ in ("fans", "temps") for t in tl[s_] if getattr(t, "near", None)]
print("edge row:", on_edge, "| not on the edge:", [j for j in order if j not in on_edge])
for t in sorted(NEAR, key=lambda t: place[t.near][0]):          # the connector's own parts directly below it
    cx_ = place[t.near][0]; w_ = t.size()[0]
    o_ = pack([t], max(M, cx_ - w_ / 2 - 4), 12.0, min(258.0, cx_ + w_ / 2 + 14), BY0 - 2, key)
    if o_: o_ = pack([t], PWR_X1, 12.0, 258.0, BY0 - 2, key)
for s_ in ("fans", "temps"): tl[s_] = [t for t in tl[s_] if t not in NEAR]
for s_ in ("fans", "temps"): tl[s_] = [t for t in tl[s_] if t not in placed_edge]
tl["power"] += [t for t in tl["fans"] if "F7" in t.pos]; tl["fans"] = [t for t in tl["fans"] if "F7" not in t.pos]   # fan fuse beside the +12V buck
VTOP = ORG_U7_BOTTOM + 3.0                                        # VMOT plane region: from below the +12V buck down to the driver band
vm_t = lambda t: any(n and (n.startswith("VMOT") or n.startswith("BRK")) for r in t.pos for n in parts[r]["pins"].values())
vtiles = [t for s_ in ("power", "drvpwr") for t in tl[s_] if vm_t(t)]
report.append(("vmot", pack(vtiles, M, VTOP, PWR_X1 - 2, BY0 - 2, key)))
for s_ in ("power", "drvpwr"): tl[s_] = [t for t in tl[s_] if not vm_t(t)]
for name, sheets, x0, x1 in cols:
    over = pack([t for s in sheets for t in tl[s]], x0, M, x1, (VTOP - 1) if name == "power" else BY0 - 2, key)
    if over:                                                     # spill-over: anywhere in the top area
        over = pack([t for s in sheets for t in tl[s] if t.name in {o[0] for o in over}], PWR_X1, M, W - M, BY0 - 2, key)
    report.append((name, over))
# supply test points sit over their own plane: TP6 (VMOT) into the VMOT area
def free_spot(ref, x0, y0, x1, y1):
    for yy in [y0 + 0.5 * i for i in range(int((y1 - y0) / 0.5))]:
        for xx in [x0 + 0.5 * i for i in range(int((x1 - x0) / 0.5))]:
            bx = tiles.box(ref, xx, yy, 0)
            if not any(tiles.hit(bx, q[:4], 1.0) for q in fixed): return xx, yy
x_, y_ = free_spot("TP6", M + 3, VTOP + 2, PWR_X1 - 4, BY0 - 4); place["TP6"] = [x_, y_, 0, "T"]; fixed.append(tiles.box("TP6", x_, y_, 0) + ("TP6",))
missing = [r for r in parts if r not in place and r not in drv and r not in mcu_refs]
for name, over in report: print(f"{name:7} not placed: {over}")
print(f"board {W} x {H} | placed {len([k for k in place if not k.startswith('_')])} + drivers {len(drv)} + mcu cluster {len(mcu_refs)} of {len(parts)} | missing {missing[:10]}")
json.dump({"vmot_top": VTOP, "board": [W, H], "band": [BX0, BY0, CW, CH, NCH], "mcu": MCU, "place": place, "copper": copper,
           "regions": [list(f) for f in fixed if f[4] in ("VIN", "VMOT", "U13", "U7", "U8", "U9", "U10", "HTR", "CANP", "cm5", "mcu cluster")]},
          open(f"{tiles.ROOT}/v2/placement.json", "w"), indent=0)
sys.exit(1 if missing or any(o for _, o in report) else 0)
