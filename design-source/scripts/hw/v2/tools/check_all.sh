#!/bin/sh
# Test sequence on one saved board: rule check, cut-off groups, true opens, high-current widths, vias in pads. usage: check_all.sh board
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig; }
B="$1"; base=${B%.kicad_pcb}; cp mainboard.kicad_pro "$base.kicad_pro" 2>/dev/null; cp mainboard.kicad_dru "$base.kicad_dru" 2>/dev/null
python3 -I tools/drc.py "$B" 8 | cut -c1-200
$KPY tools/iso2.py "$B" 2>&1 | Q | cut -c1-200
$KPY tools/opens.py "$B" 2>&1 | Q | head -1
$KPY tools/hc_check.py "$B" 2>&1 | Q | grep -v "below need: 0" | cut -c1-200
$KPY -c "
import pcbnew
b=pcbnew.LoadBoard('$B'); n=0
for v in b.GetTracks():
  if v.Type()!=pcbnew.PCB_VIA_T: continue
  for p in b.GetPads():
    if p.GetAttribute()==pcbnew.PAD_ATTRIB_SMD and p.HitTest(v.GetPosition()): n+=1; break
print('vias inside SMD pads:', n)" 2>&1 | Q
