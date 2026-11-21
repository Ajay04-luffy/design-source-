"""Export the board for Freerouting plus the router-only keep-outs. KiCad Python: dsn_out.py board.kicad_pcb out.dsn keep.json
Keep-outs: every copper area on F.Cu/B.Cu (high-current and template areas): the router may not put vias or other-net tracks into them."""
import sys, json, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM
for z in list(b.Zones()):                                        # outer pours are not part of the routing problem
    if "pour" in z.GetZoneName(): b.Remove(z)
print("DSN export:", pcbnew.ExportSpecctraDSN(b, sys.argv[2]))
keep = []
for z in b.Zones():
    if z.GetIsRuleArea() or z.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu): continue
    o = z.Outline(); keep.append({"layer": b.GetLayerName(z.GetLayer()), "pts": [(MM(o.CVertex(i).x), MM(o.CVertex(i).y)) for i in range(o.TotalVertices())]})
json.dump(keep, open(sys.argv[3], "w")); print("keep-out areas:", len(keep))
