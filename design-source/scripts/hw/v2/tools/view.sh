#!/bin/sh
# Layer pictures of a board for visual checks: view.sh board.kicad_pcb outdir [layers...]; writes <outdir>/<layer>.png
B="$1"; O="$2"; shift 2; mkdir -p "$O"; K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
for L in "$@"; do
  $K pcb export svg -l "$L,Edge.Cuts" --mode-single --fit-page-to-board --exclude-drawing-sheet --drill-shape-opt 1 -o "$O/$L.svg" "$B" > /dev/null 2>&1
  (cd "$O" && qlmanage -t -s 1400 -o . "$L.svg" > /dev/null 2>&1 && mv "$L.svg.png" "$L.png" && rm "$L.svg")
done
ls "$O"
