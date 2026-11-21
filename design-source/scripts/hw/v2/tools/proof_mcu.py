"""Phase A3: cut-out board of the MCU cluster with its scripted fan-out.  Run with KiCad's Python: proof_mcu.py out.kicad_pcb
Board 46 x 46 mm, MCU in the middle; In1/In6 ground, In4 +3V3."""
import sys, os, pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kc, mcu
OUT = os.path.abspath(sys.argv[1]); S = 46.0; C = S / 2
refs = [mcu.U] + [f"C{i}" for i in range(74, 99)] + ["FB1", "Y1"]
nets = {n for r in refs for n in kc.PARTS[r]["pins"].values() if n}
b = kc.new_board(nets); kc.outline(b, 0, 0, S, S)
for l in ("In1", "In6"): kc.zone(b, "GND", l, kc.rect(0.3, 0.3, S - 0.3, S - 0.3), 0, name=f"GND plane {l}", clr=0.25, full=False)
kc.zone(b, "+3V3", "In4", kc.rect(0.3, 0.3, S - 0.3, S - 0.3), 0, name="+3V3 plane", clr=0.3, full=False)
fps = mcu.place(b, C, C)
missing = [r for r in refs if r not in fps]
n_out, n_in, fin = mcu.copper(b, C, C)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(OUT, b)
print(f"saved | parts {len(b.GetFootprints())} (not placed: {missing}) | signal escapes {n_out} | inward vias {n_in}")
