#!/bin/sh
# Repeat Freerouting 1.9.0 on its own partly routed result until the open-connection count stops falling.
# usage: iterate19.sh <first> <last>   (iteration N reads route19/iterN.dsn, writes iterN.ses and iter(N+1).dsn)
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
R=pcb/route19
for i in $(seq "$1" "$2"); do
  python3 -I pcb/patch_dsn.py $R/iter$i.dsn $R/iter${i}_fr.dsn > /dev/null || exit 1
  (cd $R && java -Xmx8g -jar ../../tools/freerouting/freerouting-1.9.0.jar -de iter${i}_fr.dsn -do iter$i.ses -mp 30 -mt 1 > iter$i.log 2>&1)
  [ -s $R/iter$i.ses ] || { echo "iter $i: no session file" >> $R/progress.txt; exit 1; }
  $KPY pcb/apply_routes.py $R/iter$i.ses mainboard/mainboard.kicad_pcb $R/iter$((i+1)).dsn > /dev/null 2>&1
  /Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-error --format json -o $R/drc$i.json mainboard/mainboard_routed.kicad_pcb > /dev/null 2>&1
  cp mainboard/mainboard_routed.kicad_pcb $R/routed$i.kicad_pcb
  python3 -I -c "
import json,collections,sys
d=json.load(open('$R/drc$i.json')); u=d.get('unconnected_items',[])
print('iter $i: open',len(u),'violations',dict(collections.Counter(v['type'] for v in d['violations'])))" >> $R/progress.txt
done
