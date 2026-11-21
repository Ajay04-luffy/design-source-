"""Phase A2: build the cut-out board of one stepper channel (drv1) with its planned copper.  Run with KiCad's Python:
    proof_chan.py out.kicad_pcb
Board = the 32 x 63.5 mm channel cell plus 1 mm; In1/In6 ground, In4 split (+3V3 island on top, VMOT below). Writes the DSN for the router."""
import sys, os, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc, chan
OUT = os.path.abspath(sys.argv[1]); OX = OY = 1.0
nets = {n for r in chan.refmap(1).values() for n in kc.PARTS[r]["pins"].values() if n}
b = kc.new_board(nets)
kc.outline(b, 0, 0, chan.CW + 2 * OX, chan.CH + OY + 0.5)
W, H = chan.CW + 2 * OX, chan.CH + OY + 0.5
for l in ("In1", "In6"): kc.zone(b, "GND", l, kc.rect(0.3, 0.3, W - 0.3, H - 0.3), 0, name=f"GND plane {l}", clr=0.25, full=False)
chan.planes(b, 0.3, OY, W - 0.6)
fps = chan.place(b, 1, OX, OY)
ports = chan.copper(b, 1, OX, OY)
import json; json.dump(chan.KEEP, open(OUT.replace(".kicad_pcb", "_keep.json"), "w"))
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
pcbnew.SaveBoard(OUT, b)
print("saved", OUT, "| footprints", len(b.GetFootprints()), "| tracks", len(b.GetTracks()), "| zones", len(b.Zones()))
