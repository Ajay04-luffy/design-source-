#!/bin/sh
# Insert the listed seams, then route cut-off power groups and open links until a pass brings no gain. Log: route8/seam.log
# usage: seambatch.sh "REF SIDES" "REF SIDES" ...
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
B=mainboard/mainboard_routed.kicad_pcb; R=pcb/route8; D=$R/d.json; L=$R/seam.log
count() { $K pcb drc --severity-error --format json -o $D $B > /dev/null 2>&1; python3 -c "import json;d=json.load(open('$D'));print(len(d['unconnected_items']),len(d['violations']))"; }
echo "--- batch $(date +%H:%M) start: $(count)" >> $L
for s in "$@"; do set -- $s; $KPY pcb/seam.py $B $1 $2 1.6 2>&1 | grep -v "wxApp\|Debug" | cut -c1-260 >> $L; done
last=$(count); echo "after seams: $last" >> $L
for i in 1 2 3 4 5 6; do
  $KPY pcb/iso.py $B $D $R/iso.json 2>&1 | grep "^cut-off" | cut -c1-90 >> $L; $KPY pcb/maze.py $B $R/iso.json 2>&1 | grep "^jobs" | cut -c1-60 >> $L; count > /dev/null
  m=""; [ $((i % 2)) -eq 0 ] && m=swap
  $KPY pcb/maze.py $B $D $m 2>&1 | grep "^jobs" | cut -c1-60 >> $L; now=$(count); echo "pass $i: $now" >> $L
  [ "${now%% *}" -ge "${last%% *}" ] && [ $i -gt 1 ] && break; last=$now
done
echo "--- batch end $(date +%H:%M): $(count)" >> $L
