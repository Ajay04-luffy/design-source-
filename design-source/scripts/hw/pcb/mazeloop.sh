#!/bin/sh
# Local-router loop: one rip-up pass, then plain passes to re-lay what was removed; keeps the board only when the true open count falls
# and the number of rule errors does not rise. usage: mazeloop.sh <rounds>
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
B=mainboard/mainboard_routed.kicad_pcb; R=pcb/route8; D=$R/d.json
count() { $K pcb drc --severity-error --format json -o $D $B > /dev/null 2>&1; python3 -c "import json;d=json.load(open('$D'));print(len(d['unconnected_items']),len(d['violations']))"; }
set -- $1 $(count); best=$2; viol=$3; echo "mazeloop start: open $best, errors $viol" >> $R/progress.txt
for i in $(seq 1 "$1"); do
  cp $B $R/maze_keep.kicad_pcb
  for m in rip "" swap ""; do $KPY pcb/maze.py $B $D $m 2>&1 | grep -v wxApp | cut -c1-300 >> $R/maze.log; count > /dev/null; done
  set -- $1 $(count); n=$2; v=$3
  if [ "$n" -lt "$best" ] && [ "$v" -le "$viol" ]; then best=$n; viol=$v; cp $B $R/best.kicad_pcb; echo "maze round $i: open $n, errors $v" >> $R/progress.txt
  else cp $R/maze_keep.kicad_pcb $B; echo "maze round $i: open $n, errors $v - not kept, stopping" >> $R/progress.txt; count > /dev/null; exit 0; fi
done
