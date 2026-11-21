#!/bin/sh
# Phase B pipeline: placement -> board -> rules -> fan-out of fine-pitch parts -> plane pins -> DRC
cd "$(dirname "$0")" || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig; }
python3 -I place2.py | tail -1
$KPY build2.py 2>&1 | Q | tail -1 | cut -c1-40
python3 -I project.py ../mainboard.kicad_pcb > /dev/null
# high-current rails on the outer layers (maze, fixed width), then plane pins again and the checks
$KPY hc_jobs.py ../mainboard.kicad_pcb ../hc_jobs.json ../hc_widths.json 2>&1 | Q
$KPY maze.py ../mainboard.kicad_pcb ../hc_jobs.json allhc outer pad=25 hcw=../hc_widths.json 2>&1 | Q
$KPY fanout.py ../mainboard.kicad_pcb refs U40,J57,J58,U38,U39,U2,U4,U26,U36,U10 2>&1 | Q
$KPY fanout.py ../mainboard.kicad_pcb planes 2>&1 | Q
$KPY pin_jobs.py ../mainboard.kicad_pcb ../pin_jobs.json U40.22,U40.25,U40.34,U10.7 2>&1 | Q
$KPY maze.py ../mainboard.kicad_pcb ../pin_jobs.json pad=15 2>&1 | Q
$KPY iso2.py ../mainboard.kicad_pcb ../iso_jobs.json 2>&1 | Q
$KPY maze.py ../mainboard.kicad_pcb ../iso_jobs.json pad=20 2>&1 | Q
$KPY iso2.py ../mainboard.kicad_pcb 2>&1 | Q
python3 -I drc.py ../mainboard.kicad_pcb 30 | cut -c1-200
$KPY hc_check.py ../mainboard.kicad_pcb 2>&1 | Q
echo END
