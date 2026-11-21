#!/bin/sh
# After the full autoroute: import -> checks -> local-router passes, keep a pass only if opens fall and errors / cut-off groups do not rise.
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig; }
P=route/progress.txt
until [ -s route/full.ses ] && ! pgrep -f full_fr.dsn > /dev/null; do sleep 30; done
$KPY tools/import_ses.py mainboard_c4.kicad_pcb route/full.ses mainboard_c5.kicad_pcb 2>&1 | Q | tail -1 >> $P
cp mainboard.kicad_pro mainboard_c5.kicad_pro; cp mainboard.kicad_dru mainboard_c5.kicad_dru
num() { tools/check_all.sh "$1" > "$1.chk" 2>&1; e=$(sed -n 's/^errors: \([0-9]*\).*/\1/p' "$1.chk"); i=$(sed -n 's/^cut-off power groups: \([0-9]*\).*/\1/p' "$1.chk"); o=$(sed -n 's/^open connections: //p' "$1.chk"); echo "$o $e $i"; }
set -- $(num mainboard_c5.kicad_pcb); best_o=$1; best_e=$2; best_i=$3; echo "autoroute import: open $1 errors $2 cutoff $3" >> $P
cp mainboard_c5.kicad_pcb route/best.kicad_pcb
for k in 1 2 3 4; do
  cp route/best.kicad_pcb mainboard_try.kicad_pcb; cp mainboard.kicad_pro mainboard_try.kicad_pro; cp mainboard.kicad_dru mainboard_try.kicad_dru
  python3 -I tools/drc.py mainboard_try.kicad_pcb 0 > /dev/null
  $KPY tools/maze.py mainboard_try.kicad_pcb mainboard_try_drc.json $( [ $((k % 2)) -eq 0 ] && echo swap ) 2>&1 | Q | tail -1 >> $P
  set -- $(num mainboard_try.kicad_pcb); echo "maze pass $k: open $1 errors $2 cutoff $3" >> $P
  if [ "$1" -lt "$best_o" ] && [ "$2" -le "$best_e" ] && [ "$3" -le "$best_i" ]; then cp mainboard_try.kicad_pcb route/best.kicad_pcb; best_o=$1; best_e=$2; best_i=$3; else echo "  rejected" >> $P; fi
done
echo "END best open $best_o errors $best_e cutoff $best_i" >> $P
