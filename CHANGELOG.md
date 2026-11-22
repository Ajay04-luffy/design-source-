# Changelog

## 2026-11-23: Owner-supplied documents, KO-19, KO-20
- **Filed:** UM10204 (`docs/UM10204.pdf`, treated as a vendor document), MAX31856 (U32/U33), Molex 43045-0412 (J5–J14, J53) and 67643-0910 (J55/J56). INDEX.csv has no MISSING rows left. Re-ingested with documents.
- **I²C:** `i2c_pullup` cites UM10204 Table 10 (p.48) and the 0.8473 × RC formula (p.55). DSI_SDA/SCL became PASS (65 ns vs 300 ns, 78 % margin). I2C_SDA/SCL stay NEEDS-REVIEW (the AT24C32 capacitance is specified at Vcc = 5 V). Mutation 3 (100k pull-up) is now a FAIL. No check status changed.
- **TMP-05:** the MAX31856 pins all match, but the pinout page says only "TSSOP" (no pin count), so the result stays NEEDS-REVIEW.
- **KO-19** (U4 OV trip 49.8–55.3 V worst case vs the 50 V setting) and **KO-20** (brake trip worst case 54.7 V vs the TMC5160's 55 V operating maximum; absolute maximum 60 V).
- `get_block` lists checks as id + status (type via `list_checks`), so it stays under the size budget.

## 2026-11-23: Simulations page, roles and the layout workflow (before Phase 4)
- **Simulations page** (`/sims`, top-bar link): every scenario with checks, status (draft / confirmed / run), verdict, models (vendor/behavioral), author and time; filter by check and block.
- **New simulation from a bench template:** hot-swap inrush and short, buck start-up, load step and loop, brake trip, gate drive. Each opens as a draft for the usual confirm-and-run. The ideal-diode template is listed as unavailable: there's no usable LM74700 model.
  - New behavioral PDS760 Schottky (cited Vf points; weak validation). The TPS54560 vendor pin map was added for the buck templates.
- **Simulation links** on feed items and in the check panel.
- **Roles:** owner (aj), reviewer (harsha), layout (anoop), shown next to names in the feed and on reviews. Everyone can review. Token/user admin and design refresh are CLI-only, on the owner's host.
- **Layout filter** (feed and blocks panel): KO-01, KO-12, KO-16, track-current failures, DRC runs and footprint mismatches.
- **`design refresh`:** `scripts/design-refresh.sh` pulls main on the host, then `python -m app.cli design refresh --no-pull` re-ingests, re-runs ERC, DRC and verify, and records the version and git hash. Findings it created or fixed show "new in version X" or "fixed in version X".
- **`docs/LAYOUT-WORKFLOW.md`** for the layout collaborator.

## 2026-11-23: Phase 3 (SPICE, scenario specs, model library), awaiting review
- **Model library:** vendor models fetched on the host with pinned sha256 (TPS2493, TPS54560, UCC27524); 12 behavioral models from cited datasheet values. Every model reproduces at least one cited figure (validation runs); unvalidated models block a PASS.
- **TPS2493:** syntax-only translation (TABLE -> clamped pwl, numbers unchanged) fixes the gate drive in ngspice; the translated model passes 3 figures but can't run the board circuit, so the behavioral model decides (estimate); reduced-bench cross-check agrees within 1 %.
- **KO-18** (high): into a short, Q3 dissipates up to 83 W / 1.01 J over 22.9 ms (Q6 at 52 V: 74 W / 0.34 J) before the timer runs; estimate; compare with the SOA (p.6). PLIM worst case 57-123 W.
- **Simulations on the board circuits:** PWR-09 inrush (1.10 A, 116 ms), PWR-16 brake trip 53.87 V (worst 54.69 V, 0.3 V under the TMC5160 55 V; hysteresis 0.96 V), buck loops (U7 14.1 kHz, U8 21.3 kHz; margins pending the target), DRV-07 turn-off 56-58 ns vs 128 ns (PASS).
- **Re-calculate formulas** for PWR-07, 08, 10, 11, 14 and CM5-10: U4's OV trip can be as low as 49.8 V (below the 50 V supply setting; would fail the pending VMOT target).
- **Scenario specs** (draft -> confirm with the shown hash -> run), MC and sweeps on the worst case; simulation screen with Plotly and limit lines; design targets page for the reviewer; 5 new MCP tools (21 in all); report simulation section with plots.
- **Rail ranges:** regulated rails now use the regulator worst case (stricter than nominal).
- **Mutations:** 7/7 caught; mutation 3 (100k pull-up) as "NEEDS-REVIEW, would fail" until UM10204 is cited.

## 2026-11-22: Phase 2 complete
- **KO-17** (medium, NEEDS-REVIEW, PWR-05, U2/U4): the TPS2493 current-limit threshold is specified at VPROG = 4 V; the design sets VPROG ≈ 0.44 V (R7 100k / R8 12.4k from VREF; R23/R24 on U4), so the power-limit function is active. Cites datasheet p.3 and the netlist. The power-limit calculation is Phase 3.
- **I²C rise time** results are NEEDS-REVIEW until the I²C specification (NXP UM10204) is in docs/ and cited (DSI_SDA/SCL lost their PASS).
- **power_pin_rail:** rails known only by their net name use nominal ±10 % as a labelled estimate under the 30 % margin rule. 22 PASSes became NEEDS-REVIEW, mostly +3V3 parts (3.63 V is above the STM32's 3.6 V; 2.97 V is below the TMC5160's 3.0 V VCC_IO). Only a nominal voltage outside the range is a FAIL; no new FAILs.
- **Verify run:** 198 PASS (was 222), 257 NEEDS-REVIEW, 6 FAIL. Checks passing: PWR-01, MCU-07.
- **The engine lists every reason** a PASS was withheld (design note, uncited requirement, test condition, estimate margin), not just the first.
- **Seed-finding excerpts** are now checked against their datasheet pages too.
- **`docs/DOCUMENTS-NEEDED.md`:** what the owner should add (UM10204, IPC-2152, fab stackup, resistor datasheets, MAX31856, searchable versions of the image-only PDFs, vendor SPICE models).
- **Vendor SPICE models checked** (`docs-generated/spice-models-needed.md`): the unencrypted TI models for TPS2493, TPS54560 (SLVMCU1) and UCC27524 run in ngspice; the TPS62933, LM74502 and LM74700 models are encrypted.

## 2026-11-22: Phase 2 review round 1
- **DESIGN-NOTE label** for the design package's own documents (schematic reference, Schematic-Reference.md, Board-Stackup.md, README, scripts). DATASHEET-CITED is only for `docs/datasheets/` and `hw/ref/`. Design notes are context only: they never satisfy the PASS-needs-evidence guard, and a PASS whose verdict rests on a design-note value is NEEDS-REVIEW. Envelope, UI badge ("DESIGN-NOTE · context only"), reports and server instructions updated.
- **Clause coverage:** the 13 automated checks are split into statements; results say "covered N of M" and list the open ones. A check passes only when all statements are covered and pass. PWR-05's sense-resistor loss stays uncovered (no resistor datasheet in the package).
- **Datasheet test conditions** are recorded with each cited value and checked from the netlist. TPS2493: the 45–55 mV threshold is specified at VPROG = 4 V; the design has 0.44 V (R7 100k / R8 12.4k from VREF). AT24C32 pin capacitance: specified at Vcc = 5 V, TA = 25 °C (U12 runs at 3.3 V).
- **PWR-05's load** now comes from the fuse value in the netlist (F1/F2 15 A), not the power-tree note.
- **track_current at 0 % tolerance** (as hc_check.py): HE0_P (3.45 vs 3.5 mm) is now a FAIL.
- **Per-pin fingerprints** for decoupling and power_pin_rail (several pins of one part on one net no longer share a finding id).
- **Symbol-font junk** ("/c45 /g90") now counts as garbled text: 43 pages in 7 datasheets re-extracted with pdftotext. RAG eval: core 29/30 (was 30/30), owner 4/5. The new miss, "TPS54560 input voltage range", is ranking: the 20 newly readable TPS54560 pages outrank p1/p3/p4 (top 5 are all the right datasheet).
- **Verify run:** 222 PASS (was 258), 233 NEEDS-REVIEW, 6 FAIL. PASS checks: PWR-01, MCU-07 (PWR-05 dropped).
- **`scripts/fresh-clone-test.sh`:** clones GitHub main into a temporary folder, builds, runs pytest, isolated from the live stack.

## 2026-11-22: Phase 2 (rule engine, reports, mutation tests), awaiting review
- **Design model from the KiCad sources** (netlist export + board pads, tracks, vias, filled zones); ingest fills the database from it.
- **Rule engine** with 18 rules over the 111 checks. **13 checks are automated**: on the live design 3 PASS (PWR-01, PWR-05, MCU-07) and 10 NEEDS-REVIEW, mostly estimate margins under 30 % or series datasheets. 93 stay human review (evidence pre-gathered) and 5 are prototype measurements.
  - Graph rules: single-pin nets, floating inputs, decoupling placement, rail sources, ESD on connectors, polarity, pull resistors, supply limits, voltage domains, ERC attention.
  - Calculators: regulator Vout (U7/U8/U9/U10/U13), hot-swap trip current, BOOT0 level. Worst case, compared with the cited requirement.
  - `datasheet_pins`: pin-function table rows plus the package name; swaps, Q3/Q6 and series sheets never pass.
  - Pulled forward: UART crossing, I2C address, I2C pull-up rise time, track current (port of `hc_check.py`).
- **Live verification run:** 461 rule results (258 PASS, 198 NEEDS-REVIEW, 5 FAIL). The 5 FAILs are small-current rails whose current path is narrower than the design's own current rules, and the designer's `hc_check.py` agrees: USBA1_VBUS, USBA2_VBUS, VBUS_C and +5V_IO (narrowest 0.07 mm: 0.15 mm inner tracks at half weight) and CM5_3V3 (terminals not joined by copper: the J57.78 open link, KO-01).
- **Other observations:** +5V_CM5 worst-case maximum 5.226 V against 5.25 V (CM5-10, 0.5 % margin); HE0_P narrowest 3.45 mm against 3.5 mm (within the port's tolerance: NEEDS-REVIEW).
- **Verification job** (`ToolRun` kind `verify`): runs after every ERC, from the Verify button, or with `python -m app.cli verify`. It stores `rule_result` rows, rolls checks up, keeps one finding per failing subject (FIXED when gone) and writes one report per run.
- **Reports** (WeasyPrint PDF): Reports panel, Report PDF buttons on check findings, check results and verify runs, block reports from the blocks list. Whole-board reports list every PASS with its evidence for spot-checking.
- **MCP: 16 tools.** New: `list_findings`, `get_run`, `get_report`, `run_check`, `run_erc`, `run_drc`, `create_report`, `record_finding` (append-only, attributed). `get_check` shows the rule results of automated checks. Inspector script: all pass against https://review.zdime.in.
- **Mutation tests: 7/7 caught** (5 as FAIL, 2 as NEEDS-REVIEW), with no baseline FAIL on a mutated subject and no collateral FAILs. Mutation 1 is caught by decoupling as NEEDS-REVIEW (U11.49's nearest free capacitor moves to 15.4 mm), and 1b also by DRC parity (`extra_footprint` C78). Mutation 6 narrows a BRK_M segment instead of +24V_HTR, whose current flows in pours.
- **Fixed on the way:** `app/rules/data/` had been hidden by an unanchored `data/` ignore rule since step 3, so it is now committed (`/data/`). `decoupling` crashed on an IC without board pads (found by mutation 4).
- 224 tests (1 slow), UI e2e 8/8, Inspector 19/19 (2 auth checks, tools/list, 16 tool calls).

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
