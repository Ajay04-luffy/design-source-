# Changelog

## 2026-11-22: Phase 1 complete
- **Phase 1 is complete and live** at https://review.zdime.in:
  - ingest, knowledge graph, document search
  - MCP connector with 8 read-only tools, tested from the owner's own Claude
  - web UI with login, findings feed and KiCanvas viewer
  - Cloudflare tunnel
- **KO-16** (medium, board-level), evidence pinned to run `drc-20261121-230808-4c0b`:
  - 23 track ends off-centre on 16 vias of high-current nets: motor outputs M1_OA1…M10_OA1 (14 vias), VMOT_GATE (1), VMOT_P (1)
  - stores the 16 via locations; its link `/view?finding=KO-16` opens the board with a red ring on each via
  - Correction to the request: only 1 of the 23 reports is on VMOT_P.
- **Findings** can carry board `locations` and evidence pinned to a specific run (dropped if that run is missing).
- **Finding links are short** (`/view?finding=<id>`); the viewer resolves the finding's parts, nets or locations.
- **The overview stays under 12 kB untrimmed:** notes are compacted, and reasons are shown only for attention types.
- 90 tests; UI e2e 6/6.

## 2026-11-22: Review fixes before professor access
- **design_overview:**
  - `view_url` is now the main screen.
  - The ERC/DRC breakdown classifies each item as needs-attention or known-benign (single labels on connected nets, routing stubs, no-connect parity, cosmetic), at item level where the data allows.
  - Both variants are shown: project settings beside all checks on. The headline is the needs-attention count: ERC 4 of 336 (project 4/4); DRC 44 of 1,179 (project 16/585).
  - One evidence line per finding; "15 findings + 4 notes"; `short_title` (100 characters or less, cut at a word boundary); a 12 kB budget, so nothing is trimmed.
- **Run verdict:** FAIL only when an attention item is an error (e.g. unconnected items). Warnings alone give NEEDS-REVIEW.
- **Instructions and `explain_to_user`:** an evidence label next to each claim, and "AI reasoning:" before any recommendation or prioritisation.
- **Feed:**
  - The latest run per tool and the latest result per check, with counts (re-runs don't duplicate).
  - Test users (`test-` prefix, and in-process `local`) are hidden, and the existing inspector-test rows were deleted.
  - Ingest notes are grouped under "Ingest notes (4)": comment only, no accept/reject.
- **Counts:** the top bar is labelled "Checks: …". Block pills count "N failing findings" or "N checks to review".
  - KO-01, KO-11 and KO-12 are board-level: shown once, in the top bar, not in block pills.
- **PDF text:** pages with run-together words are re-extracted with `pdftotext -layout` (39 pages). Glued chunks went from 61 to 0. RAG eval unchanged: core 30/30, owner 4/5.
- 88 tests.

## 2026-11-22: Phase 1 step 9: Cloudflare tunnel live
- Named tunnel `pcb-review`, plus one CNAME, `review.zdime.in`. Ingress: `^/mcp(/.)?$` → mcp, the rest → web. `cert.pem` was deleted after routing; the tunnel runs on its credentials file.
- Verified publicly:
  - without a session, `/api/design`, `/api/parts/U10` and the design files return 401
  - `/health` and the login page are public
  - `/mcp` is 401 without a token
  - all 11 MCP Inspector checks pass through the tunnel (throwaway token, revoked)
- nginx re-resolves service names (fixes a 502 after recreating api). Every `/api/*` path needs a session, even unknown ones.
- The session cookie is HTTPS-only. Chromium logins at 127.0.0.1/localhost still work (Safari untested).

## 2026-11-22: Phase 1 (steps 2-8)
- **Docker Compose stack** (web, api, mcp, worker, db with pgvector), all on 127.0.0.1. One app image (KiCad 10 PPA + ngspice + Python 3.12 + the embedding model baked in).
- **Ingest:**
  - reproduces the Phase 0 cross-validation and block map
  - loads the parts, pins (with pad coordinates), nets, blocks, the 111 checks and the known findings KO-01…KO-15
  - persists the knowledge graph
- **ERC/DRC** run as worker jobs with every check on, saved as tool runs (ERC 336; DRC 822 / 16 unconnected / 341 parity).
- **Document search:**
  - 4,195 chunks with page numbers and INDEX match type
  - 9 image-only datasheets detected
  - eval 34/35 (core 30/30, owner 4/5)
- **MCP server at /mcp:**
  - 8 read-only tools with the evidence envelope
  - per-user bearer tokens, rate limit, audit log
  - admin CLI; Inspector end-to-end script
- **Web UI:**
  - login with rate limit
  - findings feed with Accept/Reject/Comment and a "Show lookups" toggle
  - search, Run check, Run ERC/DRC, blocks panel
  - KiCanvas viewer: jumps to the part's sheet; board net overlay
  - light and dark mode
- `docs/CONNECTOR-SETUP.md` for adding the connector in Claude.
- 59 tests; UI e2e script.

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
