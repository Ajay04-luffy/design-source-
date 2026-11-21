#!/bin/sh
# Local-router passes, keep-if-better (opens fall, rule errors stay 0, cut-off groups stay 0). usage: maze_loop.sh start.kicad_pcb passes
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig; }
P=route/loop.txt; cp "$1" lp_best.kicad_pcb
for f in lp_best lp_try; do cp mainboard.kicad_pro $f.kicad_pro; cp mainboard.kicad_dru $f.kicad_dru; done
best=$($KPY tools/opens.py lp_best.kicad_pcb 2>/dev/null | sed -n 's/open connections: //p'); echo "$(date +%H:%M) start open $best" >> $P
for k in $(seq 1 $2); do
  cp lp_best.kicad_pcb lp_try.kicad_pcb; python3 -I tools/drc.py lp_try.kicad_pcb 0 > /dev/null
  $KPY tools/maze.py lp_try.kicad_pcb lp_try_drc.json $( [ $((k % 2)) -eq 0 ] && echo swap ) $3 2>&1 | Q | tail -1 >> $P
  e=$(python3 -I tools/drc.py lp_try.kicad_pcb 0 | sed -E 's/errors: ([0-9]+).*/\1/'); o=$($KPY tools/opens.py lp_try.kicad_pcb 2>/dev/null | sed -n 's/open connections: //p')
  i=$($KPY tools/iso2.py lp_try.kicad_pcb 2>/dev/null | sed -n 's/cut-off power groups: \([0-9]*\).*/\1/p')
  echo "$(date +%H:%M) pass $k: open $o errors $e cutoff $i" >> $P
  if [ "$e" = "0" ] && [ "$i" = "0" ] && [ "$o" -lt "$best" ]; then cp lp_try.kicad_pcb lp_best.kicad_pcb; best=$o; else echo "  rejected" >> $P; fi
done
echo "END $best" >> $P
