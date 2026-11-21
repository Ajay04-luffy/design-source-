"""Remove the sections of current-carrying supply nets that are narrower than their hc_check need (outer W, inner 2 W), so maze.py can
re-route them at the need width on F/B ('fb'). KiCad Python: rip_narrow.py board.kicad_pcb   (edits in place; R2 pre-step)
Kept: anything within 2 mm of a 0.4 mm-pitch pin or between the CM5 socket rows (the agreed fine-pitch zone), and the processor cluster
and other protected areas (as in sup_widen.py)."""
import sys, math, collections, pcbnew
sys.argv += ["report"]                                          # borrow sup_widen's definitions without letting it write
src = open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "sup_widen.py")).read()
src = src[:src.index("n_split = 0")]
exec(compile(src, "sup_widen.py", "exec"))
dead = []
for t in board.GetTracks():
    n = t.GetNetname()
    if n not in NEEDW or t.Type() == pcbnew.PCB_VIA_T or not cand(t): continue
    x0, y0, x1, y1 = MM(t.GetStart().x), MM(t.GetStart().y), MM(t.GetEnd().x), MM(t.GetEnd().y)
    k = max(1, int(math.hypot(x1 - x0, y1 - y0) / 0.05))
    if any(near_fine(x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k) for i in range(k + 1)): continue
    dead.append(t)
print("narrow current-net sections removed:", len(dead), dict(collections.Counter(t.GetNetname() for t in dead)))
for t in dead: board.Remove(t)
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(sys.argv[1], board); print("saved")
