#!/usr/bin/env bash
# End-to-end MCP test with the official MCP Inspector CLI against the running stack.
# Usage: scripts/mcp-inspector-test.sh [base_url]   (default http://127.0.0.1:8080, the nginx front door)
# Creates a throwaway token for user "inspector-test" and revokes it at the end.
set -euo pipefail
BASE=${1:-http://127.0.0.1:8080}
URL="$BASE/mcp"
INSPECTOR="npx -y @modelcontextprotocol/inspector@${INSPECTOR_VERSION:-2.13.0} --cli $URL --transport http"
TOKEN=$(docker compose exec -T api python -m app.cli token create inspector-test 2>/dev/null | tail -1)
trap 'docker compose exec -T api python -m app.cli token revoke inspector-test >/dev/null' EXIT INT TERM PIPE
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
want="design_overview get_block get_check get_component get_net list_checks search_docs trace_path"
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

[ $fail = 0 ] && echo "all MCP inspector checks passed" || { echo "some checks failed"; exit 1; }
