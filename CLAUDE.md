# PCB Review Assistant

A web app that helps a professor review the rev A 3D-printer mainboard (in `design-source/`). The full spec is in `pcb-review-assistant-prompt.md`.

## Core rule
Tools verify, and the LLM explains. Every claim carries one of three labels:
- **TOOL-VERIFIED**, with a run ID
- **DATASHEET-CITED**, with file, page and the exact/series match
- **AI-REASONING**, which never counts as a PASS

Never guess part values, pins or nets.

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
- **Compose services:** `web`, `api`, `worker` (queue), `db` (Postgres + pgvector), `cloudflared`.
- **State** lives only in `./data/` plus the Postgres volume. No absolute Mac paths. Secrets come from `.env`, with a committed `.env.example`. Images build for arm64 and amd64.
- **Auth:** the app's password login is always on. Cloudflare Access with an email allow-list is an optional second layer.
- **Ops scripts (Phase 7):** `scripts/backup.sh`, `restore.sh`, `smoke-test.sh`, plus `docs/MIGRATION.md`.
- **Outbound only:** `api.anthropic.com` and Cloudflare. Everything else works offline.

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
- **Public hostname: `review.zdime.in`.** It uses a named Cloudflare Tunnel on the domain `zdime.in`, which is active on Cloudflare's free plan (registered at Wix). Only the `review` record may be touched; leave other zdime.in records alone, and never touch zdime.com. The tunnel is set up in Phase 7, or earlier only if the user asks for early access. See `docs/DEPLOYMENT.md`.
- **UI layout** is specified in the prompt's "UI layout" section: the main review screen (chat on the left, KiCanvas top right, blocks and checks bottom right) and the simulation screen. Build to it.
- **Licensed files** (`hw/ref/*` and the datasheets) are never served raw. Only cited excerpts are shown, behind login.
