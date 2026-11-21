#!/bin/sh
# Phase A2 pipeline on the channel cut-out: build -> rules -> plane stubs -> DSN -> Freerouting -> import -> DRC -> true opens.
cd "$(dirname "$0")/../proof" || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
Q() { grep -v -e assert -e swig; }
$KPY ../tools/proof_chan.py chan.kicad_pcb 2>&1 | Q | cut -c1-30
python3 -I ../tools/project.py chan.kicad_pcb > /dev/null
python3 -I ../tools/drc.py chan.kicad_pcb 0 > /dev/null
$KPY ../tools/plane_stubs.py chan.kicad_pcb chan_drc.json 2>&1 | Q
python3 -I ../tools/drc.py chan.kicad_pcb 5
$KPY -c "import pcbnew; b=pcbnew.LoadBoard('chan.kicad_pcb'); pcbnew.ExportSpecctraDSN(b,'chan.dsn')" 2>&1 | Q
python3 -I ../tools/patch_dsn.py chan.dsn chan_fr.dsn chan.kicad_pro 300 chan_keep.json
java -Xmx4g -Djava.awt.headless=true -jar ../../tools/freerouting/freerouting-2.5.0.jar --gui.enabled=false -de chan_fr.dsn -do chan.ses --router.autorouter.max_passes=${1:-6} --router.automatic_neckdown=false -mt 4 > chan_fr.log 2>&1
grep "Auto-routing pass" chan_fr.log | sed -E 's/.*(pass #[0-9]+).*\((.*)\).*/\1 \2/' | cut -c1-60
$KPY ../tools/import_ses.py chan.kicad_pcb chan.ses chan_r1.kicad_pcb 2>&1 | Q
cp chan.kicad_pro chan_r1.kicad_pro; cp chan.kicad_dru chan_r1.kicad_dru
python3 -I ../tools/drc.py chan_r1.kicad_pcb 20
$KPY ../tools/opens.py chan_r1.kicad_pcb 2>&1 | Q | head -1
# close what the router left with the local router (also the small bootstrap/sense links on switch-node nets), then re-check
python3 -I ../tools/drc.py chan_r1.kicad_pcb 0 > /dev/null
$KPY ../tools/maze.py chan_r1.kicad_pcb chan_r1_drc.json allhc 2>&1 | Q
python3 -I ../tools/drc.py chan_r1.kicad_pcb 5
$KPY ../tools/opens.py chan_r1.kicad_pcb 2>&1 | Q | head -1
