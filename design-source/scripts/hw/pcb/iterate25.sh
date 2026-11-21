#!/bin/sh
# Repeat: export the best board without fills -> Freerouting 2.5.0 (no fan-out, 1 pass) on the remaining connections -> import ->
# plane stubs -> true open count. Keeps route8/best.kicad_pcb only when the count falls. usage: iterate25.sh <first> <last>
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
R=pcb/route8; best=$(tail -1 $R/progress.txt | sed -E 's/.*open ([0-9]+).*/\1/')
for i in $(seq "$1" "$2"); do
  $KPY -c "
import pcbnew
b=pcbnew.LoadBoard('$R/best.kicad_pcb')
for z in list(b.Zones()):
    if 'pour' in z.GetZoneName(): b.Remove(z)
pcbnew.ExportSpecctraDSN(b,'$R/it$i.dsn')" > /dev/null 2>&1
  python3 -I pcb/patch_dsn.py $R/it$i.dsn $R/it${i}_fr.dsn > /dev/null || exit 1
  (cd $R && java -Xmx8g -Djava.awt.headless=true -jar ../../tools/freerouting/freerouting-2.5.0.jar --gui.enabled=false -de it${i}_fr.dsn -do it$i.ses --router.autorouter.max_passes=1 --router.fanout.enabled=false -mt 6 > it$i.log 2>&1)
  [ -s $R/it$i.ses ] || { echo "iter $i: no session file" >> $R/progress.txt; exit 1; }
  $KPY pcb/apply_routes.py $R/it$i.ses mainboard/mainboard.kicad_pcb > /dev/null 2>&1
  for k in 1 2; do
    $K pcb drc --severity-error --format json -o $R/drc_it$i.json mainboard/mainboard_routed.kicad_pcb > /dev/null 2>&1
    $KPY pcb/plane_stubs.py mainboard/mainboard_routed.kicad_pcb $R/drc_it$i.json > /dev/null 2>&1
  done
  $KPY pcb/fixups.py mainboard/mainboard_routed.kicad_pcb > /dev/null 2>&1
  n=$($KPY pcb/opens.py mainboard/mainboard_routed.kicad_pcb 2>/dev/null | sed -n 's/open connections: //p')
  echo "iter $i: open $n" >> $R/progress.txt
  if [ -n "$n" ] && [ "$n" -lt "$best" ]; then cp mainboard/mainboard_routed.kicad_pcb $R/best.kicad_pcb; best=$n; else echo "iter $i: no improvement, stopping" >> $R/progress.txt; cp $R/best.kicad_pcb mainboard/mainboard_routed.kicad_pcb; exit 0; fi
done
