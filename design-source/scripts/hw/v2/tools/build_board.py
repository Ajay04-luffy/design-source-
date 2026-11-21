"""Build hw/mainboard/mainboard.kicad_pcb from the schematic part list, netlist and hw/pcb/placement.json.
Run with KiCad's Python:  <KiCad>/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 hw/pcb/build_board.py

Stack (8 layers): F.Cu signal + parts | In1 GND | In2 signal | In3 signal | In4 power (VMOT / +24V / +3V3 split) | In5 signal |
In6 GND | B.Cu signal + small passives.  (6 layers with 3 signal layers did not route: 637 of 1227 connections left.)
"""
import json, os, sys, collections, pcbnew
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KFP = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"
OUT = f"{ROOT}/mainboard/mainboard.kicad_pcb"
OX, OY = 30.0, 30.0                                     # board origin on the page
mm = pcbnew.FromMM
P = lambda x, y: pcbnew.VECTOR2I(mm(x + OX), mm(y + OY))

parts = [p for p in json.load(open(f"{ROOT}/mainboard/partlist.json")) if p["fp"]]
pl = json.load(open(f"{ROOT}/pcb/placement.json")); W, H = pl["board"]; MARGIN = pl["margin"]; place = pl["place"]
DRV_TOP = min(place[p["ref"]][1] for p in parts if p["sheet"].startswith("drv") and p["sheet"] != "drvpwr") - 4.0

board = pcbnew.BOARD()
board.SetCopperLayerCount(8)
ds = board.GetDesignSettings(); ds.SetBoardThickness(mm(1.6))

# ---- nets ------------------------------------------------------------------------------------------
netnames = sorted({n for p in parts for n in p["pins"].values() if n})
nets = {}
for n in netnames:
    ni = pcbnew.NETINFO_ITEM(board, n); board.Add(ni); nets[n] = ni

# ---- outline and mounting holes ---------------------------------------------------------------------
def line(a, b, layer=pcbnew.Edge_Cuts, w=0.1):
    s = pcbnew.PCB_SHAPE(board); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(P(*a)); s.SetEnd(P(*b)); s.SetLayer(layer); s.SetWidth(mm(w)); board.Add(s)
for a, b in (((0, 0), (W, 0)), ((W, 0), (W, H)), ((W, H), (0, H)), ((0, H), (0, 0))): line(a, b)
def hole(name, ref, x, y):
    fp = pcbnew.FootprintLoad(f"{KFP}/MountingHole.pretty", name); fp.SetReference(ref); fp.SetValue(name); fp.SetPosition(P(x, y)); board.Add(fp)
    for pad in fp.Pads(): pad.SetNet(nets["GND"])          # plated holes bond board ground to the frame / CM5 standoffs (EMC)
for i, (x, y) in enumerate(((4, 4), (W - 4, 4), (4, H - 4), (W - 4, H - 4)), 1): hole("MountingHole_3.2mm_M3_Pad_Via", f"H{i}", x, y)
if "_cm5_module" in place:                               # CM5 standoffs: M2.5, 3.5 mm inside the module corners; module outline on the fab layer
    mx, my, mw, mh = place["_cm5_module"]
    for i, (x, y) in enumerate(((3.5, 3.5), (mw - 3.5, 3.5), (3.5, mh - 3.5), (mw - 3.5, mh - 3.5)), 5): hole("MountingHole_2.7mm_M2.5_Pad", f"H{i}", mx + x, my + y)
    for a, b in (((0, 0), (mw, 0)), ((mw, 0), (mw, mh)), ((mw, mh), (0, mh)), ((0, mh), (0, 0))):
        line((mx + a[0], my + a[1]), (mx + b[0], my + b[1]), pcbnew.F_Fab, 0.15); line((mx + a[0], my + a[1]), (mx + b[0], my + b[1]), pcbnew.F_SilkS, 0.15)

# ---- footprints -------------------------------------------------------------------------------------
missing = []; nopad = collections.Counter()
for p in parts:
    lib, name = p["fp"].split(":")
    fp = pcbnew.FootprintLoad(f"{ROOT}/mainboard/mainboard.pretty" if lib == "mainboard" else f"{KFP}/{lib}.pretty", name)
    if fp is None or p["ref"] not in place: missing.append(p["ref"]); continue
    x, y, rot, side = place[p["ref"]]
    fp.SetReference(p["ref"]); fp.SetValue(p["value"]); fp.SetFPID(pcbnew.LIB_ID(lib, name))
    fp.SetPosition(P(x, y)); fp.SetOrientationDegrees(rot)
    board.Add(fp)
    if side == "B": fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    for k, v in (("LCSC", p["lcsc"]), ("MPN", p["mpn"])):
        if v:
            try: fp.SetField(k, v)
            except Exception: pass
    for pad in fp.Pads():
        num = pad.GetNumber()
        if num in p["pins"]:
            if p["pins"][num]: pad.SetNet(nets[p["pins"][num]])
        elif num:
            nopad[(name, num)] += 1
            if "AFC07" in name and num in ("23", "24"): pad.SetNet(nets["GND"])        # FPC mounting tabs to ground

# ---- plane zones -------------------------------------------------------------------------------------
def zone(net, layer, pts, prio=0, name=""):
    z = pcbnew.ZONE(board); z.SetLayer(layer); z.SetNet(nets[net]); z.SetZoneName(name or net)
    o = z.Outline(); o.NewOutline()
    for x, y in pts: o.Append(mm(x + OX), mm(y + OY))
    z.SetAssignedPriority(prio); z.SetMinThickness(mm(0.2)); z.SetLocalClearance(mm(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.4))
    board.Add(z); return z
full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
zone("GND", pcbnew.In1_Cu, full, name="GND plane 1"); zone("GND", pcbnew.In6_Cu, full, name="GND plane 2")
# In3 is split into three planes with 0.5 mm gaps: VMOT (driver band + corridor to the VMOT parts of the power section),
# +24V (power and safety columns, plus a strip along the top edge reaching the CAN column), +3V3 (rest of the top area; 242 pads).
vm = [(place[p["ref"]][0], place[p["ref"]][1]) for p in parts if p["sheet"] == "power" and "VMOT" in p["pins"].values()]
vx0, vx1 = max(0.3, min(x for x, _ in vm) - 5), min(W - 0.3, max(x for x, _ in vm) + 5); vy0 = min(y for _, y in vm) - 5
zone("VMOT", pcbnew.In4_Cu, [(0.3, DRV_TOP), (vx0, DRV_TOP), (vx0, vy0), (vx1, vy0), (vx1, DRV_TOP), (W - 0.3, DRV_TOP), (W - 0.3, H - 0.3), (0.3, H - 0.3)], 1, "VMOT plane")
G = 0.5; T = DRV_TOP - G
colx = lambda *sh: max(place[p["ref"]][0] for p in parts if p["sheet"] in sh)
X24 = max(colx("power", "drvpwr", "safety") + 3, vx1 + 2); XS = colx("can") + 4; YS = 7.0
p24 = [(0.3, 0.3), (XS, 0.3), (XS, YS), (X24, YS), (X24, T), (vx1 + G, T), (vx1 + G, vy0 - G)]
p24 += [(vx0 - G, vy0 - G), (vx0 - G, T), (0.3, T)] if vx0 - G > 0.8 else [(0.3, vy0 - G)]
zone("+24V", pcbnew.In4_Cu, p24, 0, "+24V plane")
zone("+3V3", pcbnew.In4_Cu, [(X24 + G, YS + G), (XS + G, YS + G), (XS + G, 0.3), (W - 0.3, 0.3), (W - 0.3, T), (X24 + G, T)], 0, "+3V3 plane")
for l in (pcbnew.In1_Cu, pcbnew.In4_Cu, pcbnew.In6_Cu): board.SetLayerType(l, pcbnew.LT_POWER)     # plane layers (the autorouter keeps signals off them)
pcbnew.SaveBoard(OUT, board)
board = pcbnew.LoadBoard(OUT)                           # reload so net classes from the project file apply
ok = pcbnew.ExportSpecctraDSN(board, f"{ROOT}/pcb/route/mainboard.dsn")
print("DSN export:", ok)
print(f"board {W} x {H} mm; footprints {len(board.GetFootprints())}; nets {len(nets)}; not placed: {missing[:10]}")
print("pads without a schematic pin:", dict(collections.Counter(k[0][:30] + ":" + k[1] for k in nopad.elements()).most_common(12)))
print(f"In3: VMOT corridor x {vx0:.1f}-{vx1:.1f} from y {vy0:.1f}; band from y {DRV_TOP:.1f}; +24V up to x {X24:.1f}, strip to x {XS:.1f}; +3V3 beyond")
