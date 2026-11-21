"""Import a Freerouting session into a board that already carries scripted (locked) copper.  Run with KiCad's Python:
    import_ses.py board.kicad_pcb session.ses out.kicad_pcb
KiCad's importer replaces all tracks and vias with the session's; the session holds the scripted copper too (it was 'fix' wiring
in the DSN), but as plain unlocked items. So: remember the scripted items, import, delete session copies that duplicate a scripted
item, re-add the scripted items locked, refill zones."""
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1])
def key(t):
    if t.Type() == pcbnew.PCB_VIA_T: return ("v", t.GetNetname(), t.GetPosition().x // 1000, t.GetPosition().y // 1000)
    a, c = sorted([(t.GetStart().x // 1000, t.GetStart().y // 1000), (t.GetEnd().x // 1000, t.GetEnd().y // 1000)])
    return ("t", t.GetNetname(), t.GetLayer(), a, c)
keep = [t.Duplicate() for t in b.GetTracks() if t.IsLocked()]
keys = {key(t) for t in keep}
ok = pcbnew.ImportSpecctraSES(b, sys.argv[2])
dup = [t for t in b.GetTracks() if key(t) in keys]
for t in dup: b.Remove(t)
for t in keep: t.SetLocked(True); b.Add(t)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[3], b)
new = sum(1 for t in b.GetTracks() if not t.IsLocked())
print(f"import {ok} | scripted items kept {len(keep)} | duplicates dropped {len(dup)} | router items {new}")
