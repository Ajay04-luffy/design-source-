#!/bin/sh
# Phase A2 pipeline on the mcunel cut-out: build -> rules -> plane stubs -> DSN -> Freerouting -> import -> DRC -> true opens.
cd "$(dirname "$0")/../proof" || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
Q() { grep -v -e assert -e swig; }
$KPY ../tools/proof_mcu.py mcu.kicad_pcb 2>&1 | Q
python3 -I ../tools/project.py mcu.kicad_pcb > /dev/null
python3 -I ../tools/drc.py mcu.kicad_pcb 0 > /dev/null
[ "$2" = stubs ] && $KPY ../tools/plane_stubs.py mcu.kicad_pcb mcu_drc.json 2>&1 | Q
python3 -I ../tools/drc.py mcu.kicad_pcb 5
$KPY -c "import pcbnew; b=pcbnew.LoadBoard('mcu.kicad_pcb'); pcbnew.ExportSpecctraDSN(b,'mcu.dsn')" 2>&1 | Q
python3 -I ../tools/patch_dsn.py mcu.dsn mcu_fr.dsn mcu.kicad_pro 300
java -Xmx4g -Djava.awt.headless=true -jar ../../tools/freerouting/freerouting-2.5.0.jar --gui.enabled=false -de mcu_fr.dsn -do mcu.ses --router.autorouter.max_passes=${1:-6} -mt 4 > mcu_fr.log 2>&1
grep "Auto-routing pass" mcu_fr.log | sed -E 's/.*(pass #[0-9]+).*\((.*)\).*/\1 \2/' | cut -c1-60
$KPY ../tools/import_ses.py mcu.kicad_pcb mcu.ses mcu_r1.kicad_pcb 2>&1 | Q
cp mcu.kicad_pro mcu_r1.kicad_pro; cp mcu.kicad_dru mcu_r1.kicad_dru
python3 -I ../tools/drc.py mcu_r1.kicad_pcb 20
$KPY ../tools/opens.py mcu_r1.kicad_pcb 2>&1 | Q | head -1
