"""Freeze the routed MCU proof (hw/v2/proof/mcu_pass.kicad_pcb, MCU centre at (23, 23)) and replicate it on the board.
freeze: KiCad Python  mcu_copy.py  -> hw/v2/mcu_template.json;  apply(b, cx, cy)"""
import os, sys, json, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc
TPL = f"{kc.ROOT}/v2/mcu_template.json"; SRC = f"{kc.ROOT}/v2/proof/mcu_pass.kicad_pcb"; C = 23.0; MM = pcbnew.ToMM
LN = {"F.Cu": "F", "B.Cu": "B", "In1.Cu": "In1", "In2.Cu": "In2", "In3.Cu": "In3", "In4.Cu": "In4", "In5.Cu": "In5", "In6.Cu": "In6"}
def freeze():
    b = pcbnew.LoadBoard(SRC); out = {"tracks": [], "vias": []}
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T: out["vias"].append([t.GetNetname(), MM(t.GetPosition().x) - C, MM(t.GetPosition().y) - C, MM(t.GetWidth(pcbnew.F_Cu)), MM(t.GetDrill())])
        else: out["tracks"].append([t.GetNetname(), b.GetLayerName(t.GetLayer()), MM(t.GetStart().x) - C, MM(t.GetStart().y) - C, MM(t.GetEnd().x) - C, MM(t.GetEnd().y) - C, MM(t.GetWidth())])
    json.dump(out, open(TPL, "w")); return out
def apply(b, cx, cy):
    t = json.load(open(TPL))
    for n, l, x0, y0, x1, y1, w in t["tracks"]: kc.track(b, n, LN[l], [(cx + x0, cy + y0), (cx + x1, cy + y1)], w)
    for n, x, y, d, dr in t["vias"]: kc.via(b, n, cx + x, cy + y, d, dr)
if __name__ == "__main__":
    print({k: len(v) for k, v in freeze().items()})
