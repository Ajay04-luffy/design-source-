#!/usr/bin/env bash
# Host side: download the vendor SPICE models listed in scripts/model-sources.tsv into data/models/<MPN>/
# (gitignored: vendor licence terms, not redistributed). The app itself never goes online.
# Each zip must match its pinned sha256; PSpice-encrypted models are refused (ngspice can't run them).
# Then app/sim/translate.py writes syntax-only ngspice translations (e.g. data/models/TPS2493/model_translated.lib + diff).
# Afterwards, run the model validations in the container:  docker compose exec api python -m app.sim.validate
set -euo pipefail
cd "$(dirname "$0")/.."
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -c1-64; else shasum -a 256 "$1" | cut -c1-64; fi; }
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
ok=0; bad=0
while IFS=$'\t' read -r mpn url sha member; do
  [[ -z "${mpn// }" || "$mpn" == \#* ]] && continue
  if ! curl -fsSL -A "Mozilla/5.0" -o "$tmp" "$url"; then echo "FAIL     $mpn: download failed ($url)"; bad=$((bad+1)); continue; fi
  got=$(sha256 "$tmp")
  if [ "$got" != "$sha" ]; then echo "FAIL     $mpn: sha256 $got, expected $sha (the vendor changed the file: review, then update the list)"; bad=$((bad+1)); continue; fi
  dst="data/models/$mpn"
  mkdir -p "$dst"
  unzip -p "$tmp" "$member" | LC_ALL=C tr -d '\r' > "$dst/model.lib"
  if grep -q 'CDNENCSTART' "$dst/model.lib"; then echo "REFUSED  $mpn: PSpice-encrypted"; rm -rf "$dst"; bad=$((bad+1)); continue; fi
  cat > "$dst/meta.json" <<EOF
{"mpn": "$mpn", "url": "$url", "zip_sha256": "$sha", "member": "$member", "fetched": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
 "licence": "vendor terms in the header of model.lib; not redistributed (data/ is gitignored)"}
EOF
  echo "OK       $mpn -> $dst/model.lib"; ok=$((ok+1))
done < scripts/model-sources.tsv
echo "$ok fetched, $bad failed or refused"
# syntax-only translations for ngspice (app/sim/translate.py: every number unchanged; output and diff stay in data/)
python3 app/sim/translate.py data/models
[ "$bad" = 0 ]
