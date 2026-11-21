# Changelog

## 2026-11-22: Phase 1 step 0: no-API architecture
- Synced `pcb-review-assistant-prompt.md` (22 Nov 02:00, "NO ANTHROPIC API"): the app makes no LLM calls and exposes its tools as a remote MCP server (custom connector) at `review.zdime.in/mcp`. The web UI has a findings feed instead of a chat.
- `CLAUDE.md`: new LLM-architecture section (mcp service, bearer tokens, tool envelope, feed vs audit log); outbound traffic only to Cloudflare; Cloudflare Access must exclude `/mcp`.
- `docs/DEPLOYMENT.md`: `/mcp` ingress; the tunnel moves forward to the end of Phase 1.

## 2026-11-22: Phase 0 review fixes
- §1 now covers the V3IN diode-OR (+5V/D17 and VBUS_C/D18 → TPS62933), the brake clamp (BRAKE_ACTIVE → U11.55) and +24V_IO (probe supply). Found that the e-stop pull-up R270 is on +24V, not +24V_IO (KO-14).
- KO-03 is now cited (CM5 datasheet p. 20, 600 mA total) and marked as a likely FAIL of CM5-09.
- ERC/DRC re-run with every check on, in a temporary copy (§3a, §4a). The 280 single global labels are all benign. BZ1 lib_footprint_mismatch confirms KO-06. New KO-15: U7/U8/U9/U13 have the through-hole attribute on SMD footprints. Three DRC types are capped at 199.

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
