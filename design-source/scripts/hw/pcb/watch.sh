#!/bin/sh
# Live status of the routing loop. Refreshes every 20 s. Ctrl-C to stop watching (the router keeps running).
cd "$(dirname "$0")/route8" || exit 1
while true; do
  clear; echo "ROUTING LOOP STATUS   $(date '+%H:%M:%S')"; echo
  echo "Open connections after each round (lower is better, 0 = fully routed):"; sed 's/^/  /' progress.txt; echo
  p=$(pgrep -f "freerouting-2.5.0.jar" | tail -1)
  if [ -n "$p" ]; then echo "Router: RUNNING  (elapsed, CPU %):$(ps -o etime=,pcpu= -p "$p")"; else echo "Router: not running (between rounds, or loop finished)"; fi
  l=$(ls -t it*.log 2>/dev/null | head -1)
  [ -n "$l" ] && { echo; echo "Latest router messages ($l):"; grep -i "stage started\|pass #\|Saving\|exit" "$l" | sed -E 's/^.{24}(INFO|WARN) +(\[[^]]*\] )?//; s/ on board [^ ]+//; s/, using .*//; s/Saving output file.*/Saving result file/' | cut -c1-110 | tail -4 | sed 's/^/  /'; }
  echo; echo "The router prints one line when it starts a round and one when it ends (about 2 hours apart)."
  sleep 20
done
