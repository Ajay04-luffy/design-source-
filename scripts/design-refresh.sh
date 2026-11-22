#!/usr/bin/env bash
# Owner only, on the host: pull main, then re-ingest and re-run ERC/DRC/verify in the api container.
# Findings that appear or disappear are marked "new in version X" / "fixed in version X" in the feed.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || { echo "check out main first" >&2; exit 1; }
git pull --ff-only origin main
docker compose exec -T -e DESIGN_GIT_HASH="$(git rev-parse HEAD)" api python -m app.cli design refresh --no-pull "$@"
