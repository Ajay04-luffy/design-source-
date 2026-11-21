#!/bin/bash
# Gate C3 corner round from c3/m0 (= the fallback): re-place + rip, rail, fan-out, fixes, supplies, checks; then (no 'prep') pairs.
# Stops on the first failed step (LESSONS 57): every step's exit status is checked, not the status of its output filter.
#   c3_run.sh prep [TAG]   -> prepared board c3/TAG.kicad_pcb (default TAG r5), steps c3/TAG_q1, _rail, _fan; md5 at the end
#   c3_run.sh all  [TAG]   -> also pairs + fan-out on c3/TAG_p.kicad_pcb
# A read-only board (one handed to the reviewer) is never deleted or overwritten: the run stops and asks for a new TAG (R1c).
set -e -o pipefail
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
T=c3/${2:-r7}; B=$T.kicad_pcb; CL="177.4 108.4 214.6 145.6"
run() { "$@" > c3/step.log 2>&1 || { s=$?; grep -v -e assert -e swig -e "memory leak" -e "Debug:" c3/step.log; echo "STOP: $* failed ($s)"; exit 1; }
        grep -v -e assert -e swig -e "memory leak" -e "Debug:" -e "rail path" c3/step.log || true; }
need() { grep -q "$1" c3/step.log || { echo "STOP: $2"; exit 1; }; }
for f in ${T}_q1 ${T}_rail ${T}_fan $T ${T}_p; do
  [ -e $f.kicad_pcb ] && [ ! -w $f.kicad_pcb ] && { echo "STOP: $f.kicad_pcb is read-only (a reviewed board): use a new TAG"; exit 1; }
  rm -f $f.kicad_pcb; for e in pro dru; do cp mainboard.kicad_$e $f.kicad_$e; done
done
run $KPY tools/c3prep.py c3/m0.kicad_pcb ${T}_q1.kicad_pcb
run $KPY tools/rail5v.py ${T}_q1.kicad_pcb ${T}_rail.kicad_pcb
run $KPY tools/hc_check.py ${T}_rail.kicad_pcb '^\+5V_CM5$';       need "below need: 0 " "hc_check +5V_CM5 below need"
run python3 -I tools/drc.py ${T}_rail.kicad_pcb 10;                need "^errors: 0 " "rule errors after the rail"
cp ${T}_rail.kicad_pcb ${T}_fan.kicad_pcb
run $KPY tools/fanout.py ${T}_fan.kicad_pcb planes J63,C400 inward       # new J63's ground pins, vias under its body (LESSONS 63)
run $KPY tools/fanout.py ${T}_fan.kicad_pcb planes D65,D69               # moved clamps beside J62's cable strip (LESSONS 70)
run $KPY tools/iso2.py ${T}_fan.kicad_pcb;                         need "cut-off power groups: 0 " "cut-off power groups after fan-out"
cp ${T}_fan.kicad_pcb $B
run $KPY tools/c3_fix.py $B                                          # J57.78 boxed in by two fan-out vias (LESSONS 66)
# supplies first: links at the 0.4 mm-pitch CM5 sockets at 0.15 mm, then the rest at class width (c3/supply_w.json), never a pair net
run $KPY tools/supply_check.py $B c3/sup_jobs.json
run python3 -I tools/jobs_filter.py c3/sup_jobs.json . c3/sup_sock.json ' of J5[78] '
run python3 -I tools/jobs_filter.py c3/sup_jobs.json . c3/sup_rest.json ' of J5[78] ' not
run $KPY tools/maze.py $B c3/sup_sock.json nopairs hcw=c3/supply_fine.json pad=15
run $KPY tools/maze.py $B c3/sup_rest.json nopairs hcw=c3/supply_w.json pad=15
# links the prep itself cut: B5C_RC (rail) and the nets of the parts moved off J62's cable strip
LOCAL='^(B5C_RC|TH1_PT|TH1_RAW|TH2_PT|TH2_RAW|TH2|BLT_SIG)$'
run python3 -I tools/drc.py $B 0
run python3 -I tools/jobs_filter.py ${T}_drc.json "$LOCAL" c3/loc_jobs.json
run $KPY tools/maze.py $B c3/loc_jobs.json nopairs hcw=c3/supply_w.json pad=10
run python3 -I tools/drc.py $B 0
run python3 -I tools/jobs_filter.py ${T}_drc.json "$LOCAL" c3/loc_jobs2.json
run $KPY tools/maze.py $B c3/loc_jobs2.json nopairs swap pad=20
run $KPY tools/supply_check.py $B c3/sup_jobs2.json
run $KPY tools/maze.py $B c3/sup_jobs2.json nopairs swap hcw=c3/supply_w.json pad=25
run $KPY tools/supply_check.py $B c3/sup_jobs3.json
run $KPY tools/maze.py $B c3/sup_jobs3.json nopairs hcw=c3/supply_fine.json pad=25
# current-carrying supplies re-built from scratch on In3 / In5 at twice their hc_check width (c3/need_w_inner.json), F / B only within
# 2.5 mm of the ends at the hc_check width (maze.py deep), then locked: no wide copper across the corner's pair layers (R2-1 review)
AV="avoid=177.4,108.4,214.6,145.6 avoid=0,153,338.5,220.5 avoid=7,7,94.5,50.83 avoid=7,111,111.5,149.9 avoid=95.6,0.17,140.7,46.5"
rebuild() { run $KPY tools/net_rip.py $B "$@"
  for k in 1 2; do run $KPY tools/supply_check.py $B c3/reb_jobs.json
    run $KPY tools/maze.py $B c3/reb_jobs.json nopairs deep hcw=c3/need_w_inner.json $AV $( [ $k = 2 ] && echo "swap pad=25" || echo "pad=10" ); done; }
rebuild '^(USBA\d_VBUS|VBUS_C)$'
rebuild '^\+5V_IO$'
rebuild '^CM5_3V3$' keep=272.5,7.5,296.5,14.0                       # the J57 pin escapes stay (fine-pitch zone, c3_fix)
run $KPY tools/via_double.py $B '^USBA\d_VBUS$'                     # second via at the USB-A VBUS layer changes where there is room
run $KPY tools/islands.py $B                                         # floating supply copper left by the rips (LESSONS 69)
run $KPY tools/sup_widen.py $B                                       # supply sections to class width away from fine-pitch pins (R1c)
run $KPY tools/lock_nets.py $B '^(USBA\d_VBUS|VBUS_C|\+5V_IO|CM5_3V3)$'  # the current paths stay as built
run $KPY tools/lock_box.py $B $CL                                    # processor cluster: nothing in it can be ripped later
# checks, each a stop
run $KPY tools/net_diff.py c3/m0.kicad_pcb $B box=${CL// /,};     need "IDENTICAL" "processor cluster copper differs from the fallback"
for bx in 0,153,338.5,220.5 7,7,94.5,50.83 7,111,111.5,149.9 95.6,0.17,140.7,46.5; do   # driver row, VIN, VMOT, heaters: tracks / vias as m0
  run $KPY tools/net_diff.py c3/m0.kicad_pcb $B box=$bx;           need "IDENTICAL" "copper changed in protected box $bx"; done
run $KPY tools/supply_check.py $B;                                 need "nets not whole: 0 " "supply nets not whole"
run python3 -I tools/drc.py $B 20;                                 need "^errors: 0 " "rule errors"
run python3 -I tools/jobs_filter.py ${T}_drc.json "$LOCAL" c3/loc_left.json;   need "jobs kept: 0 " "links of the moved J62-area parts still open"
run $KPY tools/iso2.py $B;                                         need "cut-off power groups: 0 " "cut-off power groups"
run $KPY tools/fpc_spot.py $B J62 0 0 1 1 259.5 21.0 270;          need "blocking body: \[\] | blocking cable: \[\]" "J62 body or cable strip not free"
run $KPY tools/hc_check.py $B
grep -q "below need: [1-9]" c3/step.log && { echo "STOP: hc_check below need"; exit 1; }
run $KPY tools/sup_widen.py $B report
if [ "$1" = prep ]; then echo "END prep $B md5 $(md5 -q $B)"; exit 0; fi
cp $B ${T}_p.kicad_pcb
run $KPY tools/pairs.py ${T}_p.kicad_pcb c3/pair_jobs.json c3/pairs_report.json
run $KPY tools/fanout.py ${T}_p.kicad_pcb refs J63,J62,J58,J57 nopairs
run $KPY tools/fanout.py ${T}_p.kicad_pcb planes
run python3 -I tools/drc.py ${T}_p.kicad_pcb 20
run $KPY ../pcb/opens.py ${T}_p.kicad_pcb
echo "END ${T}_p.kicad_pcb md5 $(md5 -q ${T}_p.kicad_pcb)"
