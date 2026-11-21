#!/bin/sh
# Gate C2 corner: trim hanging copper, fan out the moved chips (pairs excluded), plane pins, fan-out proof. usage: c2_prep.sh board.kicad_pcb
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; Q() { grep -v -e assert -e swig -e "memory leak" -e "Debug:"; }
B="$1"; base="${B%.kicad_pcb}"; cp mainboard.kicad_pro "$base.kicad_pro"; cp mainboard.kicad_dru "$base.kicad_dru"
for i in 1 2 3 4 5 6 7 8 9 10; do
  r=$($KPY tools/trim.py "$B" 268,0,338.5,121 CAM_3V3,VBUS_C,CM5_3V3,CAM_IO0,CAM_SCL,CAM_SDA 2>/dev/null | grep removed); echo "trim $r"
  case "$r" in *"removed 0"*) break;; esac
done
$KPY tools/fanout.py "$B" refs U40,U41,U42,U45,J62,J58,J57,J54,U37,U38,U39 nopairs 2>&1 | Q | tail -1
$KPY tools/fanout.py "$B" planes 2>&1 | Q | tail -1
$KPY tools/fp_check.py "$B" U40,U41,U42,U45,U37,U38,U39 2>&1 | Q
python3 -I tools/drc.py "$B" 10
echo END
