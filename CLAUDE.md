# PCB Review Assistant

**Status (23 Nov 2026): Phase 3 built, awaiting the owner's review** (SPICE with validated vendor and behavioral models, scenario specs, simulation screen, design targets for reviewer approval, Re-calculate formulas; 21 MCP tools). Phase 2 is complete. **Next: Phase 4** (digital/interface checks, sequencing). Documents the owner should add: `docs/DOCUMENTS-NEEDED.md`. Vendor SPICE models checked for ngspice: `docs-generated/spice-models-needed.md`.

A web app plus a remote MCP server that help a professor review the rev A 3D-printer mainboard (in `design-source/`). The professor chats in his own Claude app, which calls our tools through a custom connector. The full spec is in `pcb-review-assistant-prompt.md`.

## Core rule
Tools verify, and the user's own Claude explains. **The app makes no LLM calls**: no Anthropic SDK, no API key, no model names. Tools compute verdicts and evidence server-side. Every claim carries one of four labels:
- **TOOL-VERIFIED**, with a run ID
- **DATASHEET-CITED**, with file, page and the exact/series match: vendor documents only (`docs/datasheets/`, `hw/ref/`)
- **DESIGN-NOTE**, the design package's own documents (schematic reference, notes, scripts): context only, never proof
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

## Layout
- **`design-source/`:** the design inputs, read-only (don't reorganise). Schematic in `hw/mainboard/`, board in `hw/v2/`. Ingest copies it to `data/design/<version>/`.
- **`app/`:** Python 3.12. The image (`docker/app.Dockerfile`) is shared by api, mcp and worker.
  - `core/`:
    - `db.py`: engine, `init_db()` = create_all + the idempotent `UPGRADES` list
    - `models.py`: tables
    - `graph.py`: networkx graph and `trace`
    - `rag.py`: BM25 + bge-small, RRF, refdes boost
    - `evidence.py`: the Envelope and its rules, `explain()`, `fit()`
  - `ingest/`:
    - `kicad.py`: s-expr parser
    - `validate.py`: cross-checks become findings
    - `blocks.py`
    - `docs.py`: PDF chunks with page numbers, INDEX metadata, image-only detection, reference-JSON chunks
    - `run.py`: `python -m app.ingest.run [--docs]`
  - `services.py`: the queries behind the 16 MCP tools (8 Phase 1 lookups + list_findings, get_run, get_report, run_check, run_erc, run_drc, create_report, record_finding); each returns an Envelope. MCP and REST both use them.
  - `ingest/model.py`: `build_model(root)`, the design model the rules run on, built from the KiCad sources (`kicad-cli sch export netlist` + the board file: pads, tracks, vias, filled zones). The reference JSON is enrichment only.
  - `rules/`: the rule engine (Phase 2)
    - `engine.py`: method registry, YAML loader, guards (no PASS without evidence; an estimate needs a 30 % margin; "AI reasoning:" on fixes), worst-wins roll-up
    - `defs/*.yaml`: rule definitions; `checks_map.yaml`: all 111 checks → `rules` / `human` / `prototype`
    - `graph.py` (netlist rules), `calc.py` (worst-case calculators), `datasheet.py` (pin-table rows), `digital.py` (UART, I2C), `pcb.py` (track current, port of the designer's `hc_check.py`)
    - `data/*.yaml`: cited rule data (file, page, excerpt; `tests/test_rule_data.py` finds every excerpt in its PDF)
  - `verify.py`: the verification job (results → `rule_result`, check roll-up, one finding per failing subject, FIXED on re-run, one report per run)
  - `report.py` + `templates/report.html`: Jinja2 + WeasyPrint PDF reports in `data/reports/<id>/`
  - `mutate.py`: mutation tests on a copy of the KiCad sources (`python -m app.mutate`)
  - `sim/` (Phase 3): SPICE
    - `model_map.yaml`: every model (vendor file or behavioral from cited values), its pins and its validation figures
    - `models.py` (model text, sha, deciding model = highest-priority *validated* candidate), `validate.py` (`python -m app.sim.validate`)
    - `translate.py`: syntax-only PSpice -> ngspice translation (host side, after `scripts/fetch-models.sh`)
    - `netlist.py` (subcircuit from the KiCad model, MLCC DC-bias derating), `runner.py` (ngspice batch), `measure.py`
    - `scenario.py` (spec, hash), `service.py` (draft -> confirm -> run), `execute.py` (worker job `sim`)
    - benches: `hotswap.py` (PWR-09, KO-18, cross-check), `brake.py` (PWR-16), `loop.py` (PWR-24, GSP-03), `drv07.py`
    - `targets.py` + `rules/data/targets.yaml`: design targets, approved by the reviewer in the web app
  - `mcp_server.py`: MCPServer tools, `audited` wrapper (DB session + audit_log), `BearerAuth` middleware
  - `api.py`: FastAPI for the web UI (session login, feed, review, search, locate, files, runs)
  - `auth.py`: tokens, argon2 passwords, per-IP failure rate limit
  - `kicad_runs.py`: ERC/DRC with every check on, in a temporary side-by-side copy
  - `worker.py`: Postgres queue
  - `cli.py`: tokens, users and roles (`user create <n> --role owner|reviewer|layout`, `user role`), audit, `verify`, `design refresh`
  - `refresh.py`: design refresh (re-ingest, ERC, DRC, verify; marks findings "new/fixed in version X")
  - `sim/templates.py`: bench templates for "New simulation"
  - `seed/known_findings.yaml`: KO-01…KO-15
- **`web/`:** Vite + React + Tailwind, served by nginx, which proxies `/api` and `/mcp`.
  - `src/kicanvas.ts` drives KiCanvas internals.
  - `public/kicanvas/` is the vendored build; see its `README.txt`.
- **`tests/`:** pytest runs in the api container against the database `pcb_test`.
  - `rag_eval.yaml` / `rag_eval.py`: 30 core questions + 5 owner questions
  - `e2e/ui-check.js`: browser check
- **`scripts/`:**
  - `phase0/`: frozen Phase 0 evidence scripts
  - `mcp-inspector-test.sh`
  - `ui-e2e.sh`
  - `design-refresh.sh`: the owner pulls main on the host, then refreshes in the api container
- **`docs/`:** `DEPLOYMENT.md`, `CONNECTOR-SETUP.md`. **`docs-generated/`:** Phase 0 outputs.
- **`data/`** (gitignored, root only: the rule is `/data/`): design copies, `runs/<run_id>/` raw ERC/DRC JSON, `reports/<id>/` and `reports/mutations/<ts>/`, cloudflared credentials.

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
cp .env.example .env            # then fill the secrets (openssl rand -hex 32)
docker compose up -d --build    # web on http://127.0.0.1:8080 (everything binds to localhost)
docker compose exec api python -m app.ingest.run --docs     # ingest design + index documents (~7 min for docs)
docker compose exec api python -m app.cli user create <name>      # web login
docker compose exec api python -m app.cli token create <name>     # MCP connector token (shown once)
docker compose exec api python -m pytest -q tests                 # ~6-12 min; uses database pcb_test
scripts/fresh-clone-test.sh                                       # clone GitHub main into a temp folder, build, pytest (isolated)
docker compose exec api python -m pytest -q -m slow tests/test_mutations.py   # mutation tests, ~5 min
docker compose exec api python -m app.cli verify                  # run every rule now (also queued after each ERC run)
docker compose exec api python -m app.mutate                      # mutation catch-rate table
scripts/fetch-models.sh                                           # host: vendor SPICE models into data/models (sha-pinned) + translation
docker compose exec api python -m app.sim.validate                # every model against its cited datasheet figure(s)
docker compose exec api python -m app.sim.loop                    # buck loops (also brake, drv07, hotswap modules)
docker compose exec api python -m tests.rag_eval                  # retrieval eval on the live index
scripts/mcp-inspector-test.sh   # MCP end to end with the official Inspector (throwaway token)
scripts/ui-e2e.sh               # browser check of the UI (needs playwright-cli; throwaway user)
scripts/design-refresh.sh       # owner: pull main, re-ingest, ERC/DRC/verify, mark new/fixed findings
```
Code under `app/`, `tests/` and `docs/` is bind-mounted, so restart a service to pick up changes. The web image must be rebuilt (`docker compose up -d --build web`).

## Decisions
- **Base image: `ubuntu:24.04` + `ppa:kicad/kicad-10.0-releases` + the `kicad` package.** There is no separate kicad-cli package. The official `kicad/kicad:10.x` image is amd64 only. Verified on arm64 and amd64: ERC, DRC and SPICE results match the Mac.
- **Seed the global lib tables in the image** (`cp /usr/share/kicad/template/*-lib-table ~/.config/kicad/10.0/`). Without them ERC reports thousands of bogus library errors.
- **For ngspice batch measurements, use a `.control` block.** The container has ngspice 42 and the Mac has 47, so the version is recorded per run.
- **Viewer: KiCanvas.** It renders these KiCad 10 files. It warns about the unknown zone `placement` token but carries on. kicad-cli SVG export is used for reports only.
- **DRC parity** runs from a temporary side-by-side copy, because the schematic and board live in different folders by design.
- **The board path recorded in `schematic-reference.json` (`hw/v2/fallback/best16.*`) maps to `hw/v2/mainboard.*`.** The md5s are identical.
- **Public hostname: `review.zdime.in`.** It uses a named Cloudflare Tunnel on the domain `zdime.in`, which is active on Cloudflare's free plan (registered at Wix). Only the `review` record may be touched; leave other zdime.in records alone, and never touch zdime.com. The tunnel is brought forward to the end of Phase 1, routing `/mcp` and the web UI, so the owner can test the connector. Ask the owner before any Cloudflare change. See `docs/DEPLOYMENT.md`.
- **UI layout** is specified in the prompt's "UI layout" section: the main review screen (**findings feed on the left, no built-in chat**, with Run check, search and a "Show lookups" toggle; KiCanvas top right; blocks and checks bottom right) and the simulation screen. Build to it.
- **Licensed files** (`hw/ref/*` and the datasheets) are never served raw. Only cited excerpts are shown, behind login. `/api/files` serves only `.kicad_sch` and the board, to logged-in users.

### Phase 1 decisions
- **MCP SDK 2.x:** `MCPServer` (FastMCP was renamed). Raise `ToolError` so Claude sees the message. Tool wrappers hide `s` and `user` through `__signature__`. The `trace_path` argument `from` is mapped to `from_`.
- **Our own `BearerAuth` ASGI middleware, not the SDK's OAuth auth.** The SDK's auth advertises OAuth metadata that would send the connector down an OAuth path. With our middleware, a valid token always passes, and failures are counted per `CF-Connecting-IP`, falling back to X-Forwarded-For from our nginx.
- **DNS-rebinding protection is on.** Allowed hosts are `127.0.0.1:*`, `localhost:*`, `mcp:*` plus `MCP_ALLOWED_HOSTS` (`review.zdime.in`). nginx forwards `$http_host`, so the port is kept.
- **Evidence:**
  - TOOL-VERIFIED needs a run_id. Seeded tool evidence gets the latest finished run, or is dropped if none exists.
  - DATASHEET-CITED needs a file plus a page or section.
  - Excerpts are at most 300 characters. Results are trimmed to about 8 kB by `fit()`, and `get_block` lists check IDs only.
- **Documents:** pypdf; control characters stripped; windows that are mostly glyph garbage skipped. Average text under 20 characters per page means `no_searchable_text`: 9 datasheets, including Y1/Y2, USBLC6-2 and J4. The embedding model is baked into the image, because runtime outbound traffic goes only to Cloudflare.
- **Retrieval tried and rejected:** a per-document role header on chunks. It regressed the core eval from 30/30 to 28/30 and the owner set from 4/5 to 1/5. Known miss: owner question 1 ("input voltage" against the datasheet's "supply voltage").
- **ERC/DRC jobs run with every check enabled** (§3a/§4a). Three DRC types stop at exactly 199, which means kicad-cli capped them; the summary marks them `capped`.
- **KiCanvas:**
  - It doesn't parse KiCad 10 pad nets, so board net highlighting is our own canvas overlay from `pin.x/y`, through `camera.world_to_screen`.
  - Selection must happen after the viewer's `loaded` barrier opens, and is confirmed and retried (`selectSticky`). Schematic sheet switches are re-applied until they stick.
- **The tunnel is live** (see `docs/DEPLOYMENT.md`):
  - nginx resolves `api` and `mcp` per request (Docker's internal DNS), so recreating a container doesn't leave a stale address (that caused a 502).
  - nginx proxies exactly `/mcp`.
  - An `/api/*` gate returns 401 without a session for every path except login, logout and health.
- **ERC/DRC classification** (`kicad_runs.classify`): every item is benign or needs attention (unknown types are never benign). Each job runs both the project-settings and the all-checks variant. `services.run_verdict`: FAIL only for error-severity attention items.
- **Test users use the `test-` prefix** (`auth.TEST_PREFIX`). The feed hides them, plus the in-process `local` user. pytest uses the separate database `pcb_test`.
- **Findings can carry `locations`** (board points, shown as red rings) and seed evidence with a pinned `run_id` (dropped if that run is missing). Links are `/view?finding=<id>`, resolved by `/api/locate`.
- **Findings have `scope`** (`parts` or `board`). Board-level ones (KO-01, KO-11, KO-12) are excluded from block pills and shown once in the top bar.
- **PDF extraction:** pypdf, then `pdftotext -layout` for pages with 3 or more glued tokens of 20+ letters (`docs.glued`).
- **Feed:** findings, check results and ERC/DRC runs, newest first. Audit lookups appear only with "Show lookups". Reviews target `finding:<id>`, `check_result:<id>` or `tool_run:<id>`.

### Roles and layout workflow (23 Nov)
- **Roles** live in `web_user.role`: owner (aj), reviewer (harsha), layout (anoop). All can review. Admin (tokens, users, design refresh) has no web or MCP route; it is the CLI on the owner's host. A test asserts this.
- **Accounts:** don't create anoop's account or token. The owner runs `user create anoop --role layout` and `token create anoop`.
- **Layout items:** `services.is_layout()` covers KO-01, KO-12, KO-16, rule `track_current` and `ING-FOOTPRINT`; DRC runs are added in the feed. Rule findings carry `rule_id`.
- **Design refresh:** the container has no git checkout, so the pull happens in `scripts/design-refresh.sh`. Each refresh clears the earlier marks, so `finding.change` shows what the latest refresh changed. The workflow is in `docs/LAYOUT-WORKFLOW.md`.

### Phase 3 decisions
- **Models:** vendor files only via `scripts/fetch-models.sh` (host, sha-pinned, never committed, encrypted files refused). Every model, vendor or behavioral, must reproduce at least one cited datasheet figure (a `model_validation` run per figure, tied to the model's sha256) before a check may use it; unvalidated -> NEEDS-REVIEW. Weak validations (the figure was also used in the fit) are labelled in `model_map.yaml`.
- **TPS2493:** ngspice smooths PSpice TABLE corners (gate drive -4 mA instead of +22 uA), so `translate.py` rewrites TABLE sources as clamped `pwl()` B-sources, every number unchanged (test). The translated model passes 3 cited figures but can't converge on the board circuit (VDMOS FET in the loop), so the behavioral TPS2493 decides there (estimate); a reduced bench with TI's IRF540NS agrees within 1 % (supporting only). Cross-check threshold 15 %.
- **Behavioral models** (estimates under the 30 % rule): TPS2493, IPB033N10N5LF (triode-fit VDMOS, weak validation), BSC070N10NS5 (validated on Rds at 6 V and Qg), BZT52C12, TL431, LM393, MMBTA06, TPS54560 averaged (loop only), TMC5160 gate driver.
- **Loop analysis** counts only for the externally compensated TPS54560 with cited gm, dc gain and gmps; internally compensated parts never decide. MLCC DC-bias derating is a labelled estimate (no capacitor datasheets).
- **Design targets** (`targets.yaml`, each with a reason) need the reviewer's approval in the web app (`TARGET_APPROVERS`, default harsha; append-only records). A FAIL against an unestablished limit is NEEDS-REVIEW "would fail"; the mutation judge ranks that above a plain NEEDS-REVIEW.
- **Re-calculate formulas** (`defs/formulas.yaml`, `calc:formula`): worst case at every corner of cited/netlist/estimated inputs; the check-text number is information only. Regulated rails use the regulator's worst case in power_pin_rail.
- **DRV-07:** the TMC5160 drives the bridge FETs directly (not the UCC27524).
- **UM10204** (NXP I²C specification, owner-supplied) is at `design-source/docs/UM10204.pdf` and counts as a vendor document (`VENDOR_DOCS`), so I²C rise-time limits are DATASHEET-CITED. The bus mode stays an estimate.

### Phase 2 decisions
- **Rules run on the KiCad sources, not on `schematic-reference.json`** (which is generated from the schematic), so a bug injected into the files reaches them. `build_model` takes about 3 s.
- **Evidence guards live in the engine:** a PASS needs TOOL-VERIFIED (verify run id) or DATASHEET-CITED evidence; a result that depends on an estimate (named `ESTIMATE: …` in the evidence) is NEEDS-REVIEW unless its margin is at least 30 %; our fix suggestions start with "AI reasoning:".
- **Check roll-up:** the worst result tagged with the check wins, and every mapped rule must have produced a result, or the check stays NEEDS-REVIEW. Human and prototype checks are never changed by rules. 13 checks are automated: PWR-01/04/05/21/25, MCU-07, GSP-02, DRV-01/08, FAN-04, INP-04, TMP-05, CAN-01.
- **Calculators compare with the requirement** (cited consumer supply ranges, datasheet limits, the fused load), worst case over cited tolerances; the check-text number is information only.
- **`datasheet_pins`:** PASS only when every (number, name) pair starts a row of a pin-function table on a page that names the footprint's package. Drawing lines, co-occurrence, series sheets and image-only PDFs are never a PASS.
- **`track_current` ports the designer's `hc_check.py`** (filled pours + tracks + power-path pads, eroded by W/2 per layer, inner layers at half weight, F + B in parallel). IPC-2152 chart data isn't in the repo, so the requirement is the design's own `current_rules` (1 oz outer, the owner's assumption); copper weights are estimates. Cross-checked against `hc_check.py` run with KiCad's Python in the container: same five failing small-current nets and the same narrowest widths. Results within 0.1 mm of the need (pads approximated as rectangles) are NEEDS-REVIEW (HE0_P: 3.45 vs 3.5 mm; `hc_check.py` says below need).
- **UART role at the far end** comes from the designer's net names (CM5_TXD/RXD): the CM5 datasheet calls GPIO14/15 only "GPIO". MCU roles are cited from the CubeMX XML. Links that end at a connector are NEEDS-REVIEW (the cable decides).
- **I2C rise time** uses cited pin capacitances; the 300 ns Fast-mode limit, the bus mode and the trace capacitance are named estimates (the I2C specification is not in the repo).
- **Findings from rules** have ids `R-<sha1 of the fingerprint>` (rule + refs + nets, or the message head for board-level results) and `source="rule"`; they appear in the feed collapsed under the verify run. A verify run is queued after every ERC run, as `system`.
- **`record_finding` is append-only** (a `review_action` row attributed to the token's user) and never changes a tool verdict or a finding's status. The web UI's Accept/Reject still sets a finding's status.
- **Reports:** inputs with md5 (the KiCad files the model used + the reference-validated package files), method, checks, findings, a board snapshot (kicad-cli SVG of the edge and courtyards with numbered markers), AI-labelled fixes, assumptions, ERC/DRC, all results; whole-board, check and block reports add the PASS spot-check list. The PDF is served only to logged-in users (`/api/reports/<id>/pdf`).
- **Review round 1 (owner, 22 Nov):**
  - **DESIGN-NOTE:** `Evidence` relabels any DATASHEET-CITED item outside `docs/datasheets/` and `hw/ref/` (one place, so no caller can mislabel). A PASS needs TOOL-VERIFIED or DATASHEET-CITED evidence; a PASS whose verdict rests on a design-note value (`detail["design_note_basis"]`: the current table, the VIN/VMOT/VG/VDDA rail ranges) is NEEDS-REVIEW.
  - **Clause coverage:** `checks_map.yaml` splits each automated check into `statements` (rules, optional refs, or a note why uncovered). A check is PASS only when every statement is covered and passes; results report "covered N of M". Human checks get a sentence split, 0 covered.
  - **Datasheet test conditions:** a cite may list `conditions` (`supply`, `divider`, `divider_current`, `fixed`, `range`), evaluated from the netlist in `rules/conditions.py`; "not met" or "unverified" keeps a result out of PASS. `range` (validity over the rated temperature range) is recorded, not blocking. The condition text must be on the cited page (test). TPS2493: VPROG is 0.44 V in the design, the threshold is specified at 4 V. AT24C32 pin capacitance: specified at Vcc = 5 V, TA = 25 °C.
  - **PWR-05's load** is the fuse rating in the netlist value (F1/F2 "15A"), not the power-tree note.
  - **track_current: 0 % tolerance** (as `hc_check.py`): HE0_P 3.45 < 3.5 mm is a FAIL.
  - **Per-pin rules** (decoupling, power_pin_rail) put the pin in `detail["subject"]`, which is part of the fingerprint.
  - **Owner decisions (round 2):** design-note values block a PASS; only test-point conditions block a PASS (validity ranges don't). I²C rise-time results stay NEEDS-REVIEW until NXP UM10204 is in docs/ (`detail["uncited_requirement"]`). Rails known only by net name are nominal ±10 % (a labelled estimate, 30 % margin rule) until Phase 3 computes real ranges; only the nominal outside the limit is a FAIL. The engine names every reason a PASS was withheld. KO-17: TPS2493 VPROG ≈ 0.44 V (power limit active); the PLIM/SOA calculation is Phase 3.
  - **Symbol-font junk** (`/c45 /g90 /uni…`) counts as garbled text: 43 pages in 7 datasheets re-extracted with pdftotext.
- **Mutation 6 narrows a BRK_M 2.0 mm segment, not +24V_HTR:** the heater bus current flows in pours, and every +24V_HTR track outside them is a 0.15–0.4 mm side link, so narrowing one is correctly not a defect.
