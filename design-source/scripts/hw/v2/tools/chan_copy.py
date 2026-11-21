"""Freeze the copper of the proven channel (hw/v2/proof/chan_pass.kicad_pcb, channel origin at (1, 1)) and replicate it (rulebook 5.5).
freeze: KiCad Python  chan_copy.py  -> hw/v2/chan_template.json (tracks, vias, high-current zones, Kelvin rule areas; proof planes left out)
apply(b, k, ox, oy): adds the copper for channel k at (ox, oy); net names M1_* -> Mk_*, shared nets unchanged."""
import os, sys, json, re, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc
TPL = f"{kc.ROOT}/v2/chan_template.json"; SRC = f"{kc.ROOT}/v2/proof/chan_pass.kicad_pcb"; O = 1.0
MM = pcbnew.ToMM
def freeze():
    b = pcbnew.LoadBoard(SRC); out = {"tracks": [], "vias": [], "zones": [], "keepouts": []}
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            out["vias"].append([t.GetNetname(), MM(t.GetPosition().x) - O, MM(t.GetPosition().y) - O, MM(t.GetWidth(pcbnew.F_Cu)), MM(t.GetDrill())])
        else:
            out["tracks"].append([t.GetNetname(), b.GetLayerName(t.GetLayer()), MM(t.GetStart().x) - O, MM(t.GetStart().y) - O, MM(t.GetEnd().x) - O, MM(t.GetEnd().y) - O, MM(t.GetWidth())])
    for z in b.Zones():
        pts = [(MM(p.x) - O, MM(p.y) - O) for p in [z.Outline().CVertex(i) for i in range(z.Outline().TotalVertices())]]
        if z.GetIsRuleArea(): out["keepouts"].append(pts)
        elif z.GetZoneName().startswith("hc "): out["zones"].append([z.GetNetname(), b.GetLayerName(z.GetLayer()), pts, z.GetAssignedPriority()])
    json.dump(out, open(TPL, "w")); return out
LN = {"F.Cu": "F", "B.Cu": "B", "In1.Cu": "In1", "In2.Cu": "In2", "In3.Cu": "In3", "In4.Cu": "In4", "In5.Cu": "In5", "In6.Cu": "In6"}
_t = None
def apply(b, k, ox, oy):
    global _t
    _t = _t or json.load(open(TPL)); N = lambda n: re.sub(r"^M1_", f"M{k}_", n)
    for n, l, x0, y0, x1, y1, w in _t["tracks"]: kc.track(b, N(n), LN[l], [(ox + x0, oy + y0), (ox + x1, oy + y1)], w)
    for n, x, y, d, dr in _t["vias"]: kc.via(b, N(n), ox + x, oy + y, d, dr)
    for i, (n, l, pts, pr) in enumerate(_t["zones"]): kc.zone(b, N(n), LN[l], [(ox + x, oy + y) for x, y in pts], pr + i, name=f"hc {N(n)} {LN[l]}")
    for pts in _t["keepouts"]:
        cx = sum(p[0] for p in pts) / len(pts); cy = sum(p[1] for p in pts) / len(pts); r = max(((p[0] - cx) ** 2 + (p[1] - cy) ** 2) ** 0.5 for p in pts)
        kc.no_pour(b, ox + cx, oy + cy, r, f"kelvin M{k}")
if __name__ == "__main__":
    o = freeze(); print({k: len(v) for k, v in o.items()})
