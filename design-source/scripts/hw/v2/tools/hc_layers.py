"""Per-layer narrowest section of a net between all its terminals present on that layer (pads, and clusters of >= 3 vias).
Used to state the summed width where a section runs on two layers in parallel. KiCad Python: hc_layers.py board.kicad_pcb NET [NET...]"""
import sys, collections, pcbnew
sys.argv = [sys.argv[0], sys.argv[1]] + sys.argv[2:]
src = open(__file__.replace("hc_layers.py", "hc_check.py")).read().split("def connected(")[0]
exec(compile(src.replace("ONLY = re.compile(sys.argv[2]) if len(sys.argv) > 2 else None", "ONLY = None"), "hc_check", "exec"))
def one_layer(net, L, w):
    sh = copper(net, L); e = pcbnew.SHAPE_POLY_SET(sh); e.Inflate(-mm(w / 2) + 1, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, mm(0.005)); e.Simplify()
    terms = [[p.GetPosition()] for p in pads[net] if p.IsOnLayer(L)] + [[v.GetPosition() for v in g] for g in via_terms(net)]
    hit = []
    for g in terms:
        ids = {i for i in range(e.OutlineCount()) for q in g if e.COutline(i).Collide(q, mm(w / 2) + mm(0.6))}
        if not ids: return False
        hit.append(ids)
    root = set.union(*hit) if hit else set()
    return len(hit) >= 2 and any(all(i in h for h in hit) for i in root)
for net in sys.argv[2:]:
    for L in (pcbnew.F_Cu, pcbnew.B_Cu):
        lo, hi = 0.0, 10.0
        while hi - lo > 0.05:
            mid = (lo + hi) / 2
            if one_layer(net, L, mid): lo = mid
            else: hi = mid
        print(f"{net:10} {b.GetLayerName(L)}: {lo:.2f} mm between its terminals on this layer")
