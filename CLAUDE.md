# PCB Review Assistant

A web app plus a remote MCP server that help a professor review the rev A 3D-printer mainboard (in `design-source/`). The professor chats in his own Claude app, which calls our tools through a custom connector. The full spec is in `pcb-review-assistant-prompt.md`.

## Core rule
Tools verify, and the user's own Claude explains. **The app makes no LLM calls**: no Anthropic SDK, no API key, no model names. Tools compute verdicts and evidence server-side. Every claim carries one of three labels:
- **TOOL-VERIFIED**, with a run ID
- **DATASHEET-CITED**, with file, page and the exact/series match
- **AI-REASONING**, which never counts as a PASS

Never guess part values, pins or nets.

## LLM architecture (no API; remote MCP connector)
- **`mcp` service:** official MCP Python SDK, Streamable HTTP at `/mcp`. It's reached at `https://review.zdime.in/mcp` (443) through the Cloudflare Tunnel, and Claude calls it from Anthropic's cloud.
- **Auth:** per-user bearer tokens, sent as a fixed `Authorization: Bearer` request header. They're stored as HMAC hashes with a pepper and can be revoked (CLI in Phase 1, admin page in Phase 7). Every call goes into `audit_log`. Failed tokens are rate-limited per IP, but a valid token always passes.
- **Tool envelope:** every result has `verdict`, `evidence[]` (TOOL-VERIFIED + run ID, or DATASHEET-CITED + file/page/match), `explain_to_user` (what Claude may and may not claim) and `view_url` (a deep link into the web UI).
  - Enforced in `core/evidence.py`: no PASS without a tool run or citation.
  - Results are compact and paged.
  - Server `instructions`: label every claim by its evidence, never call a check PASS without a tool result or citation, mark your own inferences as AI reasoning, and link the `view_url` or report.
- **Feed vs audit:** only verdict-bearing results (checks, findings, ERC/DRC runs) create findings-feed items. Plain lookups go to `audit_log` only.
- **The web UI and its database are the record of truth.** A chat transcript is never the record.
- **Licensed content** (datasheets, the CM5 PDF) is only ever returned as short cited excerpts.
- **Image questions:** the user's Claude reads the image itself and then calls `match_image_labels` (Phase 6).

## Layout (Phase 0)
- `design-source/` holds the design inputs. It is read-only, so don't reorganise it. The schematic is in `hw/mainboard/` and the board in `hw/v2/`.
- `scripts/phase0/inventory.py` cross-validates the sources (md5, refs, pins, nets, PCB pads, datasheets, sourcing) and asserts the known counts.
- `scripts/phase0/blockmap.py` derives the block map from the reference circuits plus the nets.
- `docs-generated/` holds the Phase 0 outputs: design-overview, spice-models-needed and data-schemas.
- `docker/phase0-archtest/` is a throwaway arm64/amd64 probe for kicad-cli and ngspice.
- `data/` (gitignored) holds all runtime state. The Phase 0 runs are in `data/phase0/`.

## Deployment (see the prompt's "Deployment & migration" section and `docs/DEPLOYMENT.md`)
- **Domain `zdime.in`, tunnel hostname `review.zdime.in`.** Named Cloudflare Tunnel; Cloudflare handles HTTPS. Touch only the `review` record, and never touch zdime.com.
- **Stage 1 (now):** Docker Compose on the owner's Mac (Apple Silicon), exposed only through `cloudflared`.
- **Stage 2 (later):** the owner's Linux server (amd64, i9 11th Gen, 128 GB RAM, 2 TB SSD, Ubuntu 24.04). Same tunnel and same URL; no VPN and no inbound ports. The worker runs SPICE sweeps and Monte Carlo in parallel (concurrency from `.env`), with a bigger embedding model. Mac defaults stay light.
- **Compose services:** `web`, `api`, `mcp`, `worker` (queue), `db` (Postgres + pgvector), `cloudflared`. Tunnel ingress sends `/mcp` to `mcp` and everything else to `web`.
- **State** lives only in `./data/` plus the Postgres volume. No absolute Mac paths. Secrets come from `.env` (DB password, session secret, MCP token pepper; **no Anthropic key**), with a committed `.env.example`. Images build for arm64 and amd64.
- **Auth:** the web UI's password login is always on; a minimal version is pulled forward to Phase 1, before the tunnel. Failed logins are rate-limited per IP. Cloudflare Access with an email allow-list is an optional second layer on the **web UI paths only**, and it **must exclude `/mcp`**, because Claude's servers can't pass an email login.
- **Ops scripts (Phase 7):** `scripts/backup.sh`, `restore.sh`, `smoke-test.sh`, plus `docs/MIGRATION.md`.
- **Outbound only to Cloudflare** (the tunnel). Inbound MCP traffic from Anthropic arrives through the tunnel. No other external services.

## Commands
```sh
python3 scripts/phase0/inventory.py                      # writes data/phase0/inventory.json
python3 scripts/phase0/blockmap.py > data/phase0/blockmap.md
kicad-cli sch erc --format json --severity-all -o data/phase0/erc.json design-source/hw/mainboard/mainboard.kicad_sch
# parity needs the schematic beside the board: copy hw/mainboard/* + hw/v2/mainboard.* into one temp dir
kicad-cli pcb drc --format json --severity-all --schematic-parity -o data/phase0/drc_parity.json <tmp>/mainboard.kicad_pcb
docker buildx build --platform linux/arm64,linux/amd64 docker/phase0-archtest
```

## Decisions
- **Base image: `ubuntu:24.04` + `ppa:kicad/kicad-10.0-releases` + the `kicad` package.** There is no separate kicad-cli package. The official `kicad/kicad:10.x` image is amd64 only. Verified on arm64 and amd64: ERC, DRC and SPICE results match the Mac.
- **Seed the global lib tables in the image** (`cp /usr/share/kicad/template/*-lib-table ~/.config/kicad/10.0/`). Without them ERC reports thousands of bogus library errors.
- **For ngspice batch measurements, use a `.control` block.** The container has ngspice 42 and the Mac has 47, so the version is recorded per run.
- **Viewer: KiCanvas.** It renders these KiCad 10 files. It warns about the unknown zone `placement` token but carries on. kicad-cli SVG export is used for reports only.
- **DRC parity** runs from a temporary side-by-side copy, because the schematic and board live in different folders by design.
- **The board path recorded in `schematic-reference.json` (`hw/v2/fallback/best16.*`) maps to `hw/v2/mainboard.*`.** The md5s are identical.
- **Public hostname: `review.zdime.in`.** It uses a named Cloudflare Tunnel on the domain `zdime.in`, which is active on Cloudflare's free plan (registered at Wix). Only the `review` record may be touched; leave other zdime.in records alone, and never touch zdime.com. The tunnel is brought forward to the end of Phase 1, routing `/mcp` and the web UI, so the owner can test the connector. Ask the owner before any Cloudflare change. See `docs/DEPLOYMENT.md`.
- **UI layout** is specified in the prompt's "UI layout" section: the main review screen (**findings feed on the left, no built-in chat**, with Run check, search and a "Show lookups" toggle; KiCanvas top right; blocks and checks bottom right) and the simulation screen. Build to it.
- **Licensed files** (`hw/ref/*` and the datasheets) are never served raw. Only cited excerpts are shown, behind login.
