# Changelog

## 2026-11-22: Prompt update
- Updated `pcb-review-assistant-prompt.md`: added the UI layout section; zdime.in is now active on Cloudflare.
- `docs/DEPLOYMENT.md`: the zone is active, so the nameserver prerequisites were removed. Added the rules (only the `review` record; never touch zdime.com).

## 2026-11-22: Deployment hostname
- Planned public hostname `review.zdime.in`, a named Cloudflare Tunnel on `zdime.in` (DNS moving from Wix to Cloudflare free). Recorded in `docs/DEPLOYMENT.md`; setup is deferred to Phase 7.

## 2026-11-22: Phase 0 arch check
- Docker buildx on linux/arm64 and linux/amd64: kicad-cli 10.0.8 and ngspice 42 install. ERC/DRC match the Mac. The RC corner is 159.15 Hz on both.
- The probe Dockerfile now installs `kicad` (no kicad-cli package) and seeds the global library tables.

## 2026-11-22: Phase 0 discovery
- Added the ingest cross-validation (`scripts/phase0/inventory.py`). All sources agree, except that erc.rpt is absent and the board path was renamed.
- Ran ERC (4 lib_symbol_mismatch warnings) and DRC (16 unconnected, 268 dangling-track/via warnings, 301 benign parity warnings).
- Wrote `docs-generated/design-overview.md` (board summary, block map, pre-loaded findings), `spice-models-needed.md` and `data-schemas.md`.
- KiCanvas renders the KiCad 10 files. The base image will be ubuntu:24.04 + the KiCad 10 PPA (the official image is amd64 only).
