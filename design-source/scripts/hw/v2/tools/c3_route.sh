#!/bin/bash
# Gate R2 attempt: pairs first (pair_jobs.json order: HDMI, DSI, CAM, USB), pair gate, fan-out, single tracks (maze.py nopairs only),
# keep-if-better passes, then every check. Modelled on c2_route.sh but on c3/ files only (no lp_* files in hw/v2).
#   c3_route.sh START TAG [passes] [jobs.json] [clear radius]
#   e.g. c3_route.sh c3/r7.kicad_pcb attempt2 4 c3/pair_jobs2.json 5     -> c3/TAG.kicad_pcb, md5 at the end of the log
set -e -o pipefail
cd "$(dirname "$0")/.." || exit 1
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
S=$1; T=c3/$2; B=$T.kicad_pcb; NP=${3:-4}; JOBS=${4:-c3/pair_jobs.json}; CR=$5; CL="177.4 108.4 214.6 145.6"
run() { "$@" > c3/step.log 2>&1 || { s=$?; grep -v -e assert -e swig -e "memory leak" -e "Debug:" c3/step.log; echo "STOP: $* failed ($s)"; exit 1; }
        grep -v -e assert -e swig -e "memory leak" -e "Debug:" c3/step.log || true; }
need() { grep -q "$1" c3/step.log || { echo "STOP: $2"; exit 1; }; }
num() { sed -n "s/$1/\1/p" c3/step.log | head -1; }
for f in $T ${T}_try; do
  [ -e $f.kicad_pcb ] && [ ! -w $f.kicad_pcb ] && { echo "STOP: $f.kicad_pcb is read-only (a reviewed board): use a new TAG"; exit 1; }
  rm -f $f.kicad_pcb; for e in pro dru; do cp mainboard.kicad_$e $f.kicad_$e; done
done
cp $S $B; chmod u+w $B
run $KPY tools/lock_box.py $B $CL                                    # cluster locked before anything can rip
# 1. pairs, then the gate: a pair that misses a target loses all its new copper
if [ -n "$CR" ]; then                                                 # attempt 2: unlocked fan-out vias in front of the pair ends
  run $KPY tools/clear_ends.py $B $JOBS $CR dry; run $KPY tools/clear_ends.py $B $JOBS $CR; fi
run $KPY tools/pair_gate.py $B snap ${T}_pre.json
run $KPY tools/pairs.py $B $JOBS ${T}_pairs.json
run $KPY tools/pair_gate.py $B gate ${T}_pre.json $JOBS
# 2. fan-out of the connectors after the pairs (LESSONS 49), plane pins
run $KPY tools/fanout.py $B refs J63,J62,J58,J57 nopairs
run $KPY tools/fanout.py $B planes
# 3. single tracks: one wide pass, then keep-if-better passes (opens fall; errors, cut-off groups stay 0; supplies stay whole)
run python3 -I tools/drc.py $B 0
run $KPY tools/maze.py $B ${T}_drc.json nopairs maxlen=260 pad=8
best=$($KPY ../pcb/opens.py $B 2>/dev/null | sed -n 's/open connections: //p'); echo "after first single pass: open $best"
for k in $(seq 1 $NP); do
  cp $B ${T}_try.kicad_pcb
  run python3 -I tools/drc.py ${T}_try.kicad_pcb 0
  run $KPY tools/maze.py ${T}_try.kicad_pcb ${T}_try_drc.json nopairs maxlen=260 pad=12 rip allhc $( [ $((k % 2)) -eq 0 ] && echo swap )
  run python3 -I tools/drc.py ${T}_try.kicad_pcb 0; e=$(num 'errors: \([0-9]*\).*')
  run $KPY tools/iso2.py ${T}_try.kicad_pcb; i=$(num 'cut-off power groups: \([0-9]*\).*')
  run $KPY tools/supply_check.py ${T}_try.kicad_pcb; w=$(num '.*nets not whole: \([0-9]*\).*')
  o=$($KPY ../pcb/opens.py ${T}_try.kicad_pcb 2>/dev/null | sed -n 's/open connections: //p')
  echo "pass $k: open $o errors $e cutoff $i supplies-not-whole $w"
  if [ "$e" = 0 ] && [ "$i" = 0 ] && [ "$w" = 0 ] && [ "$o" -lt "$best" ]; then cp ${T}_try.kicad_pcb $B; best=$o; else echo "  rejected"; fi
done
run $KPY tools/pair_gate.py $B gate ${T}_pre.json $JOBS   # again after the single tracks (they never touch pair nets)
# 4. checks (each printed; stops only on the protected cluster)
run $KPY tools/net_diff.py c3/m0.kicad_pcb $B box=${CL// /,};     need "IDENTICAL" "processor cluster copper differs from the fallback"
run $KPY ../pcb/opens.py $B
run python3 -I tools/drc.py $B 20
run $KPY tools/iso2.py $B;                                         need "cut-off power groups: 0 " "cut-off power groups (incl. GND pins of U41-U44, J58, J61)"
run $KPY tools/supply_check.py $B
run $KPY tools/hc_check.py $B
run $KPY tools/parity.py $B
run $KPY tools/viapad.py $B
run $KPY tools/pairlen.py $B
echo "END $B md5 $(md5 -q $B)"
