#!/bin/sh
# Alternative while the autorouter runs: local-router passes alone on a copy of the pre-route board (keep-if-better)
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig; }
P=route/maze_only.txt; cp mainboard_c4.kicad_pcb mz_best.kicad_pcb
for f in mz_best mz_try; do cp mainboard.kicad_pro $f.kicad_pro; cp mainboard.kicad_dru $f.kicad_dru; done
best=$($KPY tools/opens.py mz_best.kicad_pcb 2>/dev/null | sed -n 's/open connections: //p'); echo "start open $best" >> $P
for k in 1 2 3 4 5 6 7 8; do
  cp mz_best.kicad_pcb mz_try.kicad_pcb; python3 -I tools/drc.py mz_try.kicad_pcb 0 > /dev/null
  $KPY tools/maze.py mz_try.kicad_pcb mz_try_drc.json $( [ $((k % 2)) -eq 0 ] && echo swap ) 2>&1 | Q | tail -1 >> $P
  e=$(python3 -I tools/drc.py mz_try.kicad_pcb 0 | sed -E 's/errors: ([0-9]+).*/\1/'); o=$($KPY tools/opens.py mz_try.kicad_pcb 2>/dev/null | sed -n 's/open connections: //p')
  echo "pass $k: open $o errors $e" >> $P
  if [ "$e" = "0" ] && [ "$o" -lt "$best" ]; then cp mz_try.kicad_pcb mz_best.kicad_pcb; best=$o; fi
done
echo "END $best" >> $P
