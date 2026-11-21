#!/bin/sh
# Free the cut-off power pins first: route them with rip-up (may remove up to 3 blocking tracks each), then re-lay what was removed.
# Log: route8/seam.log. Does not decide keep/reject; compare the last line with the count before.
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
B=mainboard/mainboard_routed.kicad_pcb; R=pcb/route8; D=$R/d.json; L=$R/seam.log
count() { $K pcb drc --severity-error --format json -o $D $B > /dev/null 2>&1; python3 -c "import json;d=json.load(open('$D'));print(len(d['unconnected_items']),len(d['violations']))"; }
echo "--- powerrip $(date +%H:%M) start: $(count)" >> $L
$KPY pcb/iso.py $B $D $R/iso.json 2>&1 | grep "^cut-off" | cut -c1-80 >> $L
$KPY pcb/maze.py $B $R/iso.json rip 2>&1 | grep "^jobs" | cut -c1-400 >> $L; echo "after rip: $(count)" >> $L
for m in "" swap "" swap; do $KPY pcb/maze.py $B $D $m 2>&1 | grep "^jobs" | cut -c1-60 >> $L; echo "pass: $(count)" >> $L; done
$KPY pcb/iso.py $B $D $R/iso.json 2>&1 | grep "^cut-off" | cut -c1-80 >> $L
echo "--- powerrip end $(date +%H:%M)" >> $L
