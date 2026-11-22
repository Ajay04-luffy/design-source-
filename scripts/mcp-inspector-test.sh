#!/usr/bin/env bash
# End-to-end MCP test with the official MCP Inspector CLI against the running stack.
# Usage: scripts/mcp-test-inspector.sh [base_url]   (default http://127.0.0.1:8080, the nginx front door)
# Creates a throwaway token for user "test-inspector" and revokes it at the end.
set -euo pipefail
BASE=${1:-http://127.0.0.1:8080}
URL="$BASE/mcp"
INSPECTOR="npx -y @modelcontextprotocol/inspector@${INSPECTOR_VERSION:-2.13.0} --cli $URL --transport http"
TOKEN=$(docker compose exec -T api python -m app.cli token create test-inspector 2>/dev/null | tail -1)
trap 'docker compose exec -T api python -m app.cli token revoke test-inspector >/dev/null' EXIT INT TERM PIPE
fail=0
ok() { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; fail=1; }

# 1. auth: no token and a wrong token are refused before any MCP handling
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$URL" -H 'content-type: application/json' -d '{}')
[ "$code" = 401 ] && ok "no token -> 401" || bad "no token -> $code"
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$URL" -H 'authorization: Bearer pcbr_wrong' -d '{}')
[ "$code" = 401 ] && ok "wrong token -> 401" || bad "wrong token -> $code"

# 2. tools/list through the Inspector
list=$($INSPECTOR --header "Authorization: Bearer $TOKEN" --method tools/list --strict) || bad "tools/list --strict reported schema errors"
names=$(echo "$list" | python3 -c 'import json,sys; print(" ".join(sorted(t["name"] for t in json.load(sys.stdin)["tools"])))' 2>/dev/null || true)
want="create_report create_scenario design_overview get_block get_check get_component get_net get_report get_run get_scenario get_sim_result list_checks list_findings list_models record_finding run_check run_drc run_erc run_scenario search_docs trace_path"
[ "$names" = "$want" ] && ok "tools/list: $names" || bad "tools/list: $names"

# 3. one tools/call per tool; each result must carry the envelope
call() {
  local name=$1; shift
  local out
  out=$($INSPECTOR --header "Authorization: Bearer $TOKEN" --method tools/call --tool-name "$name" "$@")
  echo "$out" | python3 -c '
import json, sys
r = json.load(sys.stdin)
env = r.get("structuredContent") or {}
assert not r.get("isError"), r
for k in ("verdict", "summary", "evidence", "explain_to_user", "view_url"):
    assert k in env, k
assert env["verdict"] != "PASS" or env["evidence"]
print(env["verdict"], "|", env["summary"][:90])' && ok "$name" || bad "$name"
}
call design_overview
call get_block --tool-arg key=cm5
call get_component --tool-arg refdes=U10
call get_net --tool-arg name=CM5_3V3
call trace_path --tool-arg from=U10 --tool-arg to=J54 --tool-arg via_rails=true
call search_docs --tool-arg "query=CM5 3.3 V output maximum current"
call list_checks --tool-arg block=cm5
call get_check --tool-arg check_id=CM5-09
# Phase 2 tools (the test-inspector user is hidden from the feed; the ERC/DRC runs are real and run in the background)
call list_findings --tool-arg source=preloaded
call run_check --tool-arg check_id=PWR-05
call get_run --tool-arg run=verify
call create_report --tool-arg kind=check --tool-arg scope=PWR-05
call get_report --tool-arg report_id=latest
call record_finding --tool-arg target=KO-05 --tool-arg verdict=comment "--tool-arg=note=inspector end-to-end test"
call list_models
call create_scenario '--tool-arg=spec={"name": "Inspector: U7 feedback divider", "refs": ["R49", "R50"], "bindings": {"+12V": "V 12", "B12_FB": "open"}, "analysis": "op", "measurements": [{"name": "vfb", "fn": "final", "probe": {"v": "B12_FB"}}]}'
call run_erc
call run_drc

[ $fail = 0 ] && echo "all MCP inspector checks passed" || { echo "some checks failed"; exit 1; }
