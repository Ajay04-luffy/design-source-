"""Hand-planned fixes for the c3 prepared board, scripted so c3_run.sh reproduces them (R1b). KiCad Python: c3_fix.py board.kicad_pcb
1. J57.78 (CM5_3V3) was boxed in by the locked fan-out vias of J57.80 (CAM_SCL, 278.59, 12.38) and J57.76 (CM5_VBAT, 279.39, 12.38):
   0.3 mm between them, a 0.15 mm track needs 0.45 mm. The CM5_VBAT via moves to 279.95, 12.95 (stub down, then diagonal), and J57.78
   gets a stub straight down to its own via at 279.1, 13.3, joined on In2 to the CM5_3V3 via of J57.84 at 277.88, 12.94.
   Edits in place."""
import sys, math, pcbnew
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import kc
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM
def near(t, x, y, r=0.05):
    if t.Type() == pcbnew.PCB_VIA_T: return math.hypot(MM(t.GetPosition().x) - x, MM(t.GetPosition().y) - y) < r
    return any(math.hypot(MM(p.x) - x, MM(p.y) - y) < r for p in (t.GetStart(), t.GetEnd()))
old = [t for t in b.GetTracks() if t.GetNetname() == "CM5_VBAT" and (near(t, 279.39, 12.38) or (t.Type() != pcbnew.PCB_VIA_T and near(t, 279.5, 11.54)))]
assert any(t.Type() == pcbnew.PCB_VIA_T for t in old), "CM5_VBAT fan-out via not found at 279.39, 12.38"
for t in old: b.Remove(t)
kc.track(b, "CM5_VBAT", "F", [(279.5, 11.54), (279.5, 12.3), (279.95, 12.95)], 0.15); kc.via(b, "CM5_VBAT", 279.95, 12.95, 0.5, 0.3)
assert any(t.Type() == pcbnew.PCB_VIA_T and t.GetNetname() == "CM5_3V3" and near(t, 277.88, 12.94) for t in b.GetTracks()), "J57.84 via missing"
kc.track(b, "CM5_3V3", "F", [(279.1, 11.54), (279.1, 13.3)], 0.15); kc.via(b, "CM5_3V3", 279.1, 13.3, 0.5, 0.3)
kc.track(b, "CM5_3V3", "In2", [(279.1, 13.3), (277.88, 12.94)], 0.15)
print("removed", len(old), "CM5_VBAT items; J57.78 joined to J57.84 via In2")
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b); print("saved")
