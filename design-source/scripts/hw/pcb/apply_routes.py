"""Import the autorouter session into the board, add top/bottom ground pours, fill all zones, save.
Run with KiCad's Python: apply_routes.py [session.ses [board.kicad_pcb [next.dsn]]]"""
import os, sys, pcbnew
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[2] if len(sys.argv) > 2 else f"{ROOT}/mainboard/mainboard.kicad_pcb"; SES = sys.argv[1] if len(sys.argv) > 1 else f"{ROOT}/pcb/route/mainboard.ses"
board = pcbnew.LoadBoard(SRC)
for t in list(board.GetTracks()): board.Remove(t)                      # start from the unrouted placement every time
ok = pcbnew.ImportSpecctraSES(board, SES)
if len(sys.argv) > 3:                                               # tracks-only router input for a follow-up run on the remaining connections
    print("DSN re-export:", pcbnew.ExportSpecctraDSN(board, sys.argv[3]))
mm = pcbnew.FromMM
bb = board.GetBoardEdgesBoundingBox(); x0, y0, x1, y1 = bb.GetLeft() + mm(0.3), bb.GetTop() + mm(0.3), bb.GetRight() - mm(0.3), bb.GetBottom() - mm(0.3)
names = {z.GetZoneName() for z in board.Zones()}
gnd = board.FindNet("GND")
pours = [(pcbnew.F_Cu, "GND pour top", gnd), (pcbnew.B_Cu, "GND pour bottom", gnd), (pcbnew.In2_Cu, "GND pour inner", gnd)]
if board.GetCopperLayerCount() >= 8:      # spare copper on the two extra signal layers: +3V3 reaches the driver band (no +3V3 plane there), more ground
    pours += [(pcbnew.In3_Cu, "+3V3 pour inner", board.FindNet("+3V3")), (pcbnew.In5_Cu, "GND pour inner 2", gnd)]
for layer, nm, net in pours:
    if nm in names: continue
    z = pcbnew.ZONE(board); z.SetLayer(layer); z.SetNet(net); z.SetZoneName(nm)
    o = z.Outline(); o.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)): o.Append(x, y)
    z.SetAssignedPriority(0); z.SetMinThickness(mm(0.2)); z.SetLocalClearance(mm(0.25)); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.4))
    board.Add(z)
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(SRC.replace(".kicad_pcb", "_routed.kicad_pcb"), board)
tr = [t for t in board.GetTracks()]
vias = sum(1 for t in tr if t.Type() == pcbnew.PCB_VIA_T)
print("session import:", ok, "| track segments:", len(tr) - vias, "| vias:", vias)
