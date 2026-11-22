#!/usr/bin/env bash
# Fresh-clone test: clone the GitHub repo into a temporary folder, build the app image, run pytest there.
# Proves the repo alone is enough (nothing hidden by .gitignore, no local-only files).
# Usage: scripts/fresh-clone-test.sh [repo_url] [branch]   (default: this checkout's origin, main)
# Isolated from the running stack: own compose project, own database volume, image tag pcb-app:fresh, no ports.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=${1:-$(git remote get-url origin)}
BRANCH=${2:-main}
TMP=$(mktemp -d "${TMPDIR:-/tmp}/pcbr-fresh.XXXXXX")
P="pcbr-fresh-$$"
DC() { docker compose -p "$P" -f docker-compose.yml -f fresh.override.yml "$@"; }
cleanup() { (cd "$TMP/repo" 2>/dev/null && DC down -v --remove-orphans >/dev/null 2>&1) || true; rm -rf "$TMP"; }
trap cleanup EXIT INT TERM

git clone --quiet --depth 1 --branch "$BRANCH" "$REPO" "$TMP/repo"
cd "$TMP/repo"
echo "cloned $(git log --oneline -1)"
pw=$(openssl rand -hex 16)
sed -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$pw/" \
    -e "s#^DATABASE_URL=.*#DATABASE_URL=postgresql+psycopg://pcb:$pw@db:5432/pcb#" \
    -e "s/^MCP_TOKEN_PEPPER=.*/MCP_TOKEN_PEPPER=$(openssl rand -hex 32)/" \
    -e "s/^SESSION_SECRET=.*/SESSION_SECRET=$(openssl rand -hex 32)/" .env.example > .env
cat > fresh.override.yml <<'EOF'
services:
  api: { image: "pcb-app:fresh" }
EOF
DC build api
DC up -d db
DC run --rm api python -m pytest -q tests
