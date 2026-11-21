#!/bin/sh
# Gate C2 corner attempt: place -> trim -> pairs (their own escapes) -> fan-out of the other pins -> plane pins -> fan-out proof.
# usage: c2_run.sh tag   (in c2/)
cd "$(dirname "$0")/../c2" || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig -e "memory leak" -e "Debug:"; }
T=$1; for e in pro dru; do cp ../mainboard.kicad_$e start.kicad_$e; cp ../mainboard.kicad_$e $T.kicad_$e; done
$KPY ../tools/corner.py start.kicad_pcb $T.kicad_pcb 2>&1 | Q | grep -E "NO SPOT|saved|ripped"
for i in 1 2 3 4 5 6 7 8 9 10; do
  r=$($KPY ../tools/trim.py $T.kicad_pcb 268,0,338.5,121 CAM_3V3,VBUS_C,CM5_3V3,CAM_IO0,CAM_SCL,CAM_SDA 2>/dev/null | grep removed)
  case "$r" in *"removed 0"*) break;; esac
done
$KPY - "$T.kicad_pcb" <<'PY' 2>&1 | Q
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); f = b.FindFootprintByReference("U40"); M = pcbnew.ToMM
ep = next(p for p in f.Pads() if p.GetNumber() == "37"); g = next(p for p in f.Pads() if p.GetNumber() == "11"); e, q = ep.GetPosition(), g.GetPosition()
c = pcbnew.VECTOR2I(q.x, e.y) if abs(M(q.y - e.y)) > abs(M(q.x - e.x)) else pcbnew.VECTOR2I(e.x, q.y)
for a, z in ((e, c), (c, q)):
    t = pcbnew.PCB_TRACK(b); t.SetStart(a); t.SetEnd(z); t.SetWidth(pcbnew.FromMM(0.2)); t.SetLayer(pcbnew.B_Cu); t.SetNet(ep.GetNet()); t.SetLocked(True); b.Add(t)
pcbnew.SaveBoard(sys.argv[1], b); print("hub exposed pad tied to its GND pin")
PY
$KPY ../tools/fanout.py $T.kicad_pcb refs U40,U41,U42,U45,U37,U38,U39 nopairs 2>&1 | Q | tail -1
$KPY ../tools/pairs.py $T.kicad_pcb pair_jobs.json 2>&1 | Q
$KPY ../tools/fanout.py $T.kicad_pcb refs J62,J58,J57,J54,J63 nopairs 2>&1 | Q | tail -1
$KPY ../tools/fanout.py $T.kicad_pcb planes 2>&1 | Q | tail -1
$KPY ../tools/fp_check.py $T.kicad_pcb U40,U41,U42,U45,U37,U38,U39 2>&1 | Q
python3 -I ../tools/drc.py $T.kicad_pcb 20
$KPY ../tools/opens.py $T.kicad_pcb 2>&1 | Q | head -1
echo END
