#!/usr/bin/env bash
# Browser check of the web UI against the running stack (needs playwright-cli: npm i -g @playwright/cli).
# Creates a throwaway web user "test-e2e", runs tests/e2e/ui-check.js, deletes the user. Screenshots: /tmp/pcbr-ui-*.png
set -euo pipefail
cd "$(dirname "$0")/.."
export E2E_PASSWORD=$(openssl rand -hex 12)
docker compose exec -T -e PCBR_PASSWORD="$E2E_PASSWORD" api python -m app.cli user create test-e2e >/dev/null
# the check runs inside playwright-cli's background process, which doesn't see this shell's env: inline the password
check=$(mktemp "${TMPDIR:-/tmp}/ui-check.XXXXXX")
sed "s/process.env.E2E_PASSWORD/'$E2E_PASSWORD'/" tests/e2e/ui-check.js > "$check"
trap 'rm -f "$check"; docker compose exec -T api python -m app.cli user delete test-e2e >/dev/null; playwright-cli close >/dev/null 2>&1 || true' EXIT INT TERM
playwright-cli delete-data >/dev/null 2>&1 || true   # start logged out (closes the browser, so before open)
playwright-cli open >/dev/null
if ! out=$(playwright-cli --raw run-code --filename="$check" 2>&1); then echo "$out" | tail -20; exit 1; fi
out=$(echo "$out" | tail -1)
echo "$out"
echo "$out" | python3 -c '
import json, re, sys
r = json.loads(json.loads(sys.stdin.read()))
checks = {
  "check totals shown (3+ automated passes)": int(re.search(r"(\d+) pass", r["totals"]).group(1)) >= 3 and "to review" in r["totals"] and "1 blocked" in r["totals"],
  "feed shows the verify run and groups rule findings": r["verify"] >= 1 and r["ruleGroup"] == 1,
  "Reports panel opens a verification report PDF": r["reportPdf"] == "application/pdf %PDF",
  "feed shows KO-03": r["ko03"] == 1,
  "schematic jumps to J57 on cm5.kicad_sch": "J57 on cm5.kicad_sch" in r["schStatus"],
  "board selects J57 and rings 13 CM5_3V3 pads": "J57 selected" in r["pcbStatus"] and "13 net pads" in r["pcbStatus"],
  "search finds U10": r["search"].startswith("U10 TPS62933"),
  "KO-16 link opens the board with 16 via rings": "rings mark 16 locations" in r["ko16"],
  "design targets page lists pending targets": r.get("targetsPending", 0) >= 1,
  "simulation screen draws the Plotly chart and the models": r.get("simPlot", 0) >= 1 and r.get("simModels") == 1,
  "simulations list filters by check (PWR-16)": r.get("simRows", 0) >= 2,
  "new simulation from a template opens a draft": r.get("simDraft") == 1,
  "draft is confirmed and queued": r.get("simQueued") == 1,
  "Layout filter shows KO-16 and DRC, hides KO-03": r.get("layoutKO16", 0) >= 1 and r.get("layoutKO03") == 0 and r.get("layoutDrc", 0) >= 1,
}
for k, ok in checks.items():
    print("PASS " if ok else "FAIL ", k)
sys.exit(0 if all(checks.values()) else 1)'
