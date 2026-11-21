"""Hand routes for the opens the local router could not finish (its jobs end at pads that sit inside other-net copper outlines,
or the part is boxed in). KiCad Python: patch_c2.py in out. Every item is checked by DRC afterwards (check_all.sh)."""
import sys, os, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM
def tr(n, layer, pts, w=0.25): kc.track(b, n, layer, pts, w)
def vi(n, x, y): kc.via(b, n, x, y, 0.5, 0.3)
# ideal-diode controller gate pin to the two FET gate vias (In2)
vi("VIN_GATE", 51.2, 16.4); tr("VIN_GATE", "F", [(51.2, 17.7), (51.2, 16.4)]); tr("VIN_GATE", "In2", [(51.2, 16.4), (48.5, 16.4), (44.0, 20.9), (44.0, 26.18), (39.53, 26.18)])
vi("VMOT_GATE", 45.7, 118.9); tr("VMOT_GATE", "F", [(45.7, 120.2), (45.7, 118.9)]); tr("VMOT_GATE", "In2", [(45.7, 118.9), (42.5, 122.1), (42.5, 130.23), (39.38, 130.23)])
# input-sense diodes to their source copper (the F area ends 2 mm away)
tr("VIN_F", "F", [(35.7, 35.7), (35.7, 33.2)], 0.4); tr("VMOT_F", "F", [(35.7, 139.7), (35.7, 137.2)], 0.4)
# 100 mA PTCs to the heater bus area; bus test point moved onto the bus
tr("+24V_HTR", "F", [(111.7, 36.7), (111.7, 32.0)], 0.4); tr("+24V_HTR", "F", [(103.1, 35.6), (103.1, 33.6), (106.6, 32.0)], 0.4)
tp = b.FindFootprintByReference("TP13"); tp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(111.0), pcbnew.FromMM(26.6)))
# brake comparator: back-side parts joined on B, comparator pins through vias on In3
tr("BRK_12V", "B", [(28.5, 84.5), (31.5, 84.5)], 0.2); tr("BRK_12V", "B", [(30.3, 87.5), (32.9, 87.5)], 0.2); tr("BRK_12V", "B", [(31.5, 84.5), (31.5, 87.5)], 0.2)
tr("BRK_REF", "B", [(34.5, 84.5), (34.5, 87.5)], 0.2)
vi("BRK_REF", 23.3, 85.6); tr("BRK_REF", "F", [(23.3, 87.5), (23.3, 85.6)], 0.2); vi("BRK_REF", 35.6, 86.0)
tr("BRK_REF", "In3", [(23.3, 85.6), (23.3, 82.9), (35.6, 82.9), (35.6, 86.0)], 0.2); tr("BRK_REF", "B", [(35.6, 86.0), (34.5, 87.5)], 0.2); tr("BRK_REF", "F", [(35.6, 86.0), (36.6, 87.4), (38.0, 87.4)], 0.2)
vi("BRK_12V", 24.6, 94.4); tr("BRK_12V", "F", [(24.6, 92.5), (24.6, 94.4)], 0.2); vi("BRK_12V", 31.5, 88.8)
tr("BRK_12V", "In3", [(24.6, 94.4), (29.0, 94.4), (32.4, 91.0), (32.4, 89.6), (31.5, 88.8)], 0.2); tr("BRK_12V", "B", [(31.5, 88.8), (31.5, 87.5)], 0.2)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[2], b); print("patched")
