#!/bin/sh
# Gate C2 corner attempt, part 2: the remaining signals with the local router (pair copper is locked and never ripped).
# usage: c2_route.sh tag     (works on c2/<tag>.kicad_pcb, result c2/<tag>_r.kicad_pcb, log in route/loop.txt)
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig -e "memory leak" -e "Debug:"; }
T=c2/$1; cp $T.kicad_pcb ${T}_r.kicad_pcb; for e in pro dru; do cp mainboard.kicad_$e ${T}_r.kicad_$e; done; R=${T}_r.kicad_pcb
$KPY tools/pin_jobs.py $R c2/pin_jobs.json U40.22,U40.25,U40.34 2>&1 | Q | tail -1
$KPY tools/maze.py $R c2/pin_jobs.json pad=15 2>&1 | Q | tail -1
$KPY tools/iso2.py $R c2/iso_jobs.json 2>&1 | Q | tail -1
$KPY tools/maze.py $R c2/iso_jobs.json pad=20 2>&1 | Q | tail -1
python3 -I tools/drc.py $R 0 > /dev/null
$KPY tools/maze.py $R ${R%.kicad_pcb}_drc.json maxlen=260 pad=8 2>&1 | Q | tail -1
echo "$(date +%H:%M) $1 after first pass: $($KPY tools/opens.py $R 2>/dev/null | head -1)" >> route/loop.txt
tools/maze_loop.sh $R 4 "maxlen=260 pad=12 rip allhc"
cp lp_best.kicad_pcb ${T}_best.kicad_pcb; for e in pro dru; do cp mainboard.kicad_$e ${T}_best.kicad_$e; done
tail -6 route/loop.txt
