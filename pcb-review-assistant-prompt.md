# Build brief: PCB Review Assistant (paste into Claude Code)

> How to use: create an empty repo, unzip `Printer-Mainboard-latest-26-11-21.zip` (the full 123 MB package) into `design-source/` **without changing its folder layout**, open Claude Code in the repo, switch to **plan mode**, and paste everything below the line.

> **Latest update (22 Nov, 02:00): NO ANTHROPIC API.** The app never calls an LLM itself. It exposes its tools as a **remote MCP server (custom connector)**. The professor, and I, chat in our **own Claude app**, which calls those tools. The web UI keeps the viewer, dashboard, simulation screen, reports and review workflow, but has no built-in chat. See the new "LLM architecture" section. This overrides every earlier mention of the Anthropic API, chat panels and `ANTHROPIC_API_KEY`.
>
> **Earlier update (22 Nov, 01:45):** added a "UI layout" section (main review screen and simulation screen). Domain decided: **zdime.in** is active on Cloudflare (free plan, registered at Wix), hostname `review.zdime.in`.
>
> **Earlier update (22 Nov, 00:10):** the full package now includes 76 datasheets with `INDEX.csv`, the CM5 datasheet, STM32 pin data, `Board-Stackup.md` and the original scripts. The datasheet downloader is no longer needed. Impedance is still blocked until the fab stackup is chosen.
>
> **Earlier update (21 Nov, 23:55):** Inputs section rewritten for the real design package (3D-printer mainboard, KiCad 10). KiCad 10 is now required. Added a datasheet downloader, a missing-stackup rule, and the use of the 111 existing validation checks as the verification checklist.
>
> **Earlier update (21 Nov, 23:35):** server has a 2 TB SSD; its OS is moving from Ubuntu 20.04 to 24.04 LTS before the migration.
>
> **Earlier update (21 Nov, 23:30):** target server specs added under "Deployment & migration" (x86_64, i9 11th Gen, 128 GB RAM).
>
> **Earlier update (21 Nov):** no VPN. The professor reaches the app only through a Cloudflare Tunnel, first from my Mac and then from my own server, on the same URL.
>
> **Earlier update (21 Nov):** hosting is now "Mac + Cloudflare Tunnel first, then migrate to my own local server". See the "Deployment & migration" section below; it replaces the old VM-hosting line.

---

You are building **PCB Review Assistant**: a hosted web app plus a remote MCP server that help an electronics professor review my 8-layer KiCad board faster. He chats with **his own Claude**, which uses this tool through a custom connector. He uploads images, asks Claude to simulate and verify circuits, and gets a report after every verification. The web app shows the viewer, dashboard, simulations and reports.

## LLM architecture: no API, remote MCP connector
- **The app makes no LLM calls.** No Anthropic SDK, no API key, no local model. Everything the app does itself is deterministic.
- **Remote MCP server** at `https://review.zdime.in/mcp`, using the Streamable HTTP transport and the official MCP Python SDK. It runs as an `mcp` compose service behind the same Cloudflare Tunnel, on port 443 (custom connectors can't use other ports). Claude reaches it from Anthropic's cloud, so it must be publicly reachable through the tunnel.
- **Auth for the MCP endpoint:** a long random bearer token per user (me, the professor), sent as a fixed request header, which the custom-connector setup supports. Tokens are stored hashed, can be revoked from an admin page, and every call is logged with the user and tool. OAuth is optional later. **Cloudflare Access must not cover `/mcp`** (Claude's servers can't pass an email login); it may still cover the web UI.
- **Tools** (typed inputs and outputs, each result carrying its evidence labels and a deep link into the web UI):
  - `design_overview`, `get_block`, `get_component(refdes)`, `get_net(name)`, `trace_path(from,to)`;
  - `search_docs(query, refdes?)`, returning chunks with file, page and INDEX.csv match type;
  - `list_checks(filter)`, `get_check(id)`, `run_check(id)`;
  - `run_erc`, `run_drc`;
  - `propose_sim(request)`, which returns an editable scenario spec and does **not** run it; then `run_sim(spec_id)`;
  - `match_image_labels(refdes[], part_numbers[], net_labels[])`, which Claude calls after reading an uploaded image itself, and which returns the matched design region and a confidence score;
  - `get_report(id)`, `create_report(...)`;
  - `record_finding(check_id, verdict, note)`, which saves the professor's accept, reject or comment decision, attributed to his token.
- **Tool outputs must be self-explaining**, because the final wording is written by the user's Claude, not by us:
  - each result includes a `verdict`, an `evidence[]` list with labels (`TOOL-VERIFIED` + run ID / `DATASHEET-CITED` + file/page/match type), and an `explain_to_user` field telling Claude what it may and may not claim (for example "series-level datasheet: don't state the exact part rating");
  - each result includes a `view_url` (the viewer highlight, the simulation screen or the report).
  
  Also set the MCP server `instructions`: label every claim by evidence, never call a check PASS without a tool or citation, mark your own inferences as AI reasoning, and link the report.
- **The web UI is the record of truth.** Verdicts, findings and reports live in the app's database. A chat transcript is never the record.
- Keep tool results compact (summaries plus links, with paging), so they fit in a chat context.
- Licensed content (datasheets, the CM5 PDF): tools return only short cited excerpts, never whole files.
- Write `docs/CONNECTOR-SETUP.md`: step-by-step for a non-technical user to add the custom connector in the Claude app (name, URL, request header with their token), turn it on in a chat, and test it with "Give me the design overview".

## Non-negotiable principle: tools verify, the LLM explains
- Deterministic engines are the source of truth: KiCad netlist/PCB files, kicad-cli ERC/DRC, ngspice, and Python calculators. The LLM (Claude) orchestrates tools, interprets results and explains them. It must never "verify" something only by reasoning.
- Every claim shown to the professor carries one of these evidence labels:
  - `TOOL-VERIFIED`: produced by ERC, DRC, SPICE or a calculator, with the run ID attached.
  - `DATASHEET-CITED`: backed by a retrieved document chunk (file + page).
  - `AI-REASONING`: an inference with no tool or citation. Show it visually distinct and never mark it as a pass.
- Every simulation states which models it used. A vendor SPICE model and an ideal or behavioral stand-in must be labelled differently, and every behavioral stand-in gets a warning.
- If the design data can't answer a question, say so. Don't guess part values, pin numbers or net names.

## Inputs (already in the repo, under `design-source/`)
The board is a **3D-printer mainboard, rev A**: 10× TMC5160A stepper drivers, an STM32H743IIT6 MCU, a Raspberry Pi CM5 socket, 24 V logic and a 24–48 V motor supply. It has 8 layers, measures 338 × 220 mm, and has 1,179 parts, 802 connected nets and 22 sheets. The schematic is frozen pending review. The layout is ~99 % routed, with 16 open links. Read `design-source/README.md` first. It lists every file, what is done and what is pending.
- `hw/mainboard/`: the schematic project (`mainboard.kicad_pro`, root `mainboard.kicad_sch` plus 21 sub-sheets), the project symbol lib, 5 custom footprints, the lib tables, and `mainboard.net` (KiCad export).
- `hw/v2/`: **the board layout as a separate KiCad project** (`mainboard.kicad_pcb`, `.kicad_pro`, `.kicad_dru`). The schematic and PCB live in different folders: treat them as one design linked by refdes and net names, and don't "fix" the layout of the folders. Run DRC with the `.kicad_dru` beside the board. 8 footprints exist only on the PCB (mounting holes H1–H8); that's expected.
- `hw/mainboard/partlist.json` (per-part ref, value, footprint, sheet, LCSC code, MPN, pin→net map) and `netlist.json` (802 connected nets); `hw/gen/parts.json` (generator part data).
- `docs/schematic-reference/schematic-reference.json`: **the primary structured source**, with sheets, power tree, operating states, 138 MCU pins, circuits, per-part and per-net data, **111 validation checks** (`id`, `chapter`, `type`, `text`), current rules and board facts. `Schematic-Reference.md` holds the same content as text.
- `docs/Schematic-Validation-Manual.pdf` (79 pages, the same 111 checks with IDs like `CM5-08`) and `docs/Schematic-all-sheets.pdf` (22 sheets).
- `.pcba-workflow/sourcing-lock.csv`: 153 part types with MPN, manufacturer, status (146 PASS, 7 USER_REVIEW), **`datasheet_url` for every row**, lifecycle and evidence.

How to use these inputs:
- **The 111 checks are the verification checklist.** Seed the rule engine and the coverage matrix from `checks[]`, keeping their IDs. Map each one to an automated method where possible. Mark the rest `HUMAN-REVIEW`, with the evidence pre-gathered for the professor. Reports and findings reference check IDs.
- **Cross-validate the sources on ingest.** Parse the `.kicad_sch` files and `mainboard.net` yourself, compare them against `partlist.json`, `netlist.json` and `schematic-reference.json`, and the PCB against the schematic. Verify the md5s listed in `schematic-reference.json` → `meta.sources`. Any mismatch is a finding, not something to paper over. The scripts it lists are under `scripts/` (same relative paths). `erc.rpt` isn't included, so regenerate ERC yourself.
- **Datasheets:** `docs/datasheets/` has 76 PDFs covering 76 of the 79 non-passive part types. `docs/datasheets/INDEX.csv` maps each file to its refs, MPN, source and a `check` result (exact-part match or series match). Index them with that metadata, and show the `check` value on every citation so a series-level sheet is never presented as exact-part evidence. `INDEX.csv` marks 3 as MISSING (MAX31856MUD+T, Molex 43045-0412, Molex 67643-0910). Answers about those parts must say no datasheet is loaded, and I'll add them later to the same folder (re-ingest on change). Passives (74 types) have only LCSC links, in `docs/datasheet-links.csv`.
- `hw/ref/cm5-datasheet.pdf` (Raspberry Pi CM5 datasheet), `hw/ref/STM32H743IITx.xml` (CubeMX pin and alternate-function data: use it for the MCU pin-mux checks) and `hw/ref/cm5_pins.json` (CM5 connector pin list). These are licensed for my own use: never expose the raw files publicly, only cited excerpts inside the logged-in app.
- `scripts/`: the original generator and check scripts (`hw/gen/pinmap.py`, `check_pins.py`, `hw/v2/tools/hc_check.py`, `parity.py`, `pairlen.py`, `iso2.py`, `supply_check.py`, `hw/pcb/opens.py`, the manual and reference builders). They expect KiCad's Python and some routing work files that aren't included. Read them to learn the methods and reproduce their numbers with your own tested code; don't execute them as-is in the app.
- **Stackup:** `docs/Board-Stackup.md` gives the measured layer roles (In1/In6 solid GND, In4 split power, In3 signals with a weak reference), track widths, net classes and target impedances (USB 90 Ω, HDMI/CSI/DSI 100 Ω, CAN ~120 Ω). The board still has **no dielectric data** (no `(stackup …)` in the `.kicad_pcb`). Run the reference-plane checks now (pairs on In3 or crossing the In4 split = FAIL). Impedance numbers stay `BLOCKED: no stackup` until I supply the fab stackup in `data/stackup.yaml` (layer order, copper weights, dielectric thickness, Er).
- **SPICE models:** none exist, and no simulation was ever run. Phase 0 lists the models needed. I'll download vendor models myself into `data/models/` (licences vary).
- Known open items from the README (16 open links, HDMI U43/U44 unconnected pads `CM5-08`, CM5 3V3 camera/display load `CM5-09`, Q3/Q6 TO-263-3 vs -2 footprint, U2/U4 pinout vs datasheet, BZ1 footprint, the J4 2×5 vs 2×7 mismatch, the Y1/Y2 series-only crystal sheets, the unread F3/F12 rating rows) must appear in the dashboard as pre-loaded findings from day one.

## Tech stack (change it only with a stated reason)
- Backend: Python 3.12, FastAPI, Pydantic, SQLAlchemy and Postgres with pgvector (SQLite is fine for local dev).
- KiCad: **KiCad 10** `kicad-cli` (required: the `.kicad_pcb` is KiCad 10 format, version 20260206) with the standard symbol and footprint libraries, inside the Docker image, for netlist export, ERC/DRC with JSON output, and SVG/PDF rendering of sheets. Use `kiutils` (or an sexpr parser) for deep reads of `.kicad_sch` and `.kicad_pcb`.
- Graph: build a **Design Knowledge Graph** (networkx in memory, persisted in Postgres) of components, pins, nets, sheets, power rails, functional blocks and interfaces.
- RAG: chunk the PDFs (keep the page numbers) and the JSON. Use hybrid retrieval: BM25 plus embeddings (local `fastembed`/bge by default, so there is no extra API key). Attach part-number and refdes metadata to every chunk so a lookup on "U7" pulls in U7's datasheet.
- LLM: **none in the app.** The tools are exposed over a remote MCP server (see "LLM architecture"). Image reading is done by the user's own Claude, which then calls `match_image_labels`.
- Simulation: **ngspice** (via PySpice or subprocess), with plots in Plotly and matplotlib for the reports.
- Frontend: Next.js (or React + Vite) and Tailwind. Embed **KiCanvas** (an open-source browser viewer for KiCad files) to show the live schematic and PCB, and highlight the refdes and nets mentioned in chat. Check in Phase 0 that KiCanvas renders these KiCad 10 files. If it doesn't, fall back to SVGs exported by `kicad-cli`, with a clickable refdes overlay.
- Reports: HTML report → PDF (WeasyPrint or Playwright), stored with full history.
- Deploy: Docker Compose only (no serverless). Password login is always on, since the design is confidential. HTTPS. See "Deployment & migration".

## Deployment & migration (build for this from day one)
- **Stage 1, now:** run on my Mac (Apple Silicon) with Docker Compose, exposed to the professor through a **Cloudflare Tunnel** (`cloudflared` as its own compose service). Use a **named tunnel** on the hostname **`review.zdime.in`**. The domain zdime.in is active on my Cloudflare account (free plan; registration stays at Wix, nameservers point to Cloudflare). Leave every other zdime.in record alone, and never touch zdime.com.
- **Stage 2, later:** move to my own Linux server, still exposed **only** through the Cloudflare Tunnel (no VPN, no open inbound ports, no port forwarding). The tunnel moves with the app, so the professor's URL doesn't change. Server: Linux x86_64 (amd64), Intel i9 11th Gen (8 cores / 16 threads), 128 GB RAM, 2 TB SSD, Ubuntu 24.04 LTS (being upgraded from 20.04), Docker + sudo available, always on, outbound HTTPS OK. With that much headroom, let the `worker` run SPICE sweeps and Monte Carlo in parallel (concurrency set via `.env`), and use a higher-quality local embedding model there. Keep the Mac defaults light.
- Keep the app's own password login on, and document an optional Cloudflare Access (Zero Trust) policy in front of the **web UI paths only** as a second layer (an email allow-list for me and the professor). It must **exclude `/mcp`**, which is protected by its bearer tokens.
- Portability rules:
  - Compose services: `web` (frontend), `api`, `worker` (sim and verification jobs on a queue), `db` (Postgres + pgvector), `cloudflared` (the only way in from outside; Cloudflare handles HTTPS).
  - All state lives in `./data/` (design files, uploads, reports, model library) plus the Postgres volume. No absolute Mac paths. Config and secrets come from `.env`, with a committed `.env.example`.
  - Images must build for **both arm64 and amd64**. Check in Phase 0 that kicad-cli and ngspice install on both architectures, and report back.
  - Provide `scripts/backup.sh` (pg_dump plus a tar of `./data`), `scripts/restore.sh`, and `scripts/smoke-test.sh` (health checks, one ERC run, one SPICE run on a known circuit, one report generated).
  - Write `docs/MIGRATION.md` with the step-by-step move from Mac to server, including moving the Cloudflare Tunnel so the professor's URL doesn't change.
- The app needs outbound HTTPS only to Cloudflare, for the tunnel. Inbound MCP traffic from Anthropic arrives through the tunnel. No other external services.

## UI layout (build to this arrangement)
Plain, flat, readable UI. Light and dark mode. Sentence-case labels. Desktop first, but usable on a tablet.

**Main review screen**
- **Top bar:** board name and revision, live totals (`pass` / `fail` / `to review` / `blocked` across the 111 checks), and a Reports button.
- **Left, about 55 % width: findings feed** (replaces the chat panel; there is no built-in chat). It lists the latest tool results and findings, newest first, whether they came from the professor's Claude through the connector or from a button in the UI. Each item shows:
  - a verdict badge (Pass / Fail / Needs review / Blocked) and the check ID (for example `CM5-09`);
  - a short summary;
  - evidence lines, each with its label badge: `DATASHEET-CITED` (file, page, plus the INDEX.csv match type), `TOOL-VERIFIED` (tool and run ID, clickable), and `AI-REASONING` for any note recorded from Claude's reasoning (visibly different, never a pass);
  - Accept / Reject / Comment / Report PDF buttons.
  
  Add a "Run check" button and a search box over parts, nets and checks, so the UI is usable without chat. Add a small "Open in Claude" help link to CONNECTOR-SETUP.
- **Right, top: viewer.** KiCanvas with Schematic / PCB tabs and the current file name. The refdes and nets in the selected finding, or opened through a tool's `view_url`, are highlighted. Clicking a refdes jumps to it.
- **Right, bottom: blocks and checks.** One row per functional block, each with its status pill (for example "9 / 9", "2 fail", "14 to review", "Blocked: no stackup"). Clicking a row filters the coverage list.

**Simulation screen** (opens from a tool's `view_url`, a finding or the run list)
- **Header:** run number, circuit name, overall Pass / Fail badge.
- **Left column, three cards:**
  - Scenario: input, stimulus and timing, editable **before** the run, with the plain-English request converted into this form for the professor to confirm;
  - Pass criteria: each limit against the measured value;
  - Models used: a `Vendor` badge or a `Behavioral` warning badge per model.
- **Right: interactive plot** (Plotly): voltage and current against time, limit lines drawn as red dashed lines, zoom and hover readout. Under it, a "How it was tested" line (simulator, step size, stimulus). Buttons: Run again, Sweep a parameter, Report PDF.

**Other screens:**
- Reports list, with filters by check ID, block and date.
- Image analysis: the uploaded image beside the matched schematic region, with the match confidence.
- Coverage dashboard: a grid of all 111 checks by status, filterable by block and status.

## Core features
1. **Design overview and block map.** On ingest, automatically split the design into functional blocks (power tree, MCU/processor, memory, sensors, comms, connectors, protection, and so on). Each block gets its components, its interfaces to other blocks (shared nets and buses), its power rails, and a "what needs to be verified here" checklist.
2. **Chat, through the user's own Claude.** The professor asks anything ("what does the U3 block do?", "what's on the 3V3 rail?", "is the I2C pull-up right?"). His Claude calls the MCP tools, the answers cite netlist evidence and datasheets, and each result links to the KiCanvas highlight.
3. **Image upload.** The professor uploads a screenshot or photo into his Claude chat. Claude reads the refdes, part numbers and net labels itself, then calls `match_image_labels`, which **matches them against the knowledge graph**. On a match, the answer comes from the real design data: what the circuit is, how it works, which blocks it interfaces with, and what to verify. On a weak match or none, label the result as image-only interpretation and show the match confidence. If the image isn't from this design (say, a textbook circuit), analyze it generically and offer to simulate it from an extracted netlist that he confirms first.
4. **Verification engine.** Rules are written declaratively (YAML: id, description, applicable block types, method/tool, pass criteria, severity). Each result is PASS / FAIL / NEEDS-REVIEW with its evidence. Coverage:
   - **ERC / schematic:** kicad-cli ERC, plus custom rules: unconnected or floating inputs, missing decoupling per power pin (against datasheet recommendations), pull-ups and pull-downs on open-drain or reset/boot pins, single-pin nets, voltage-domain mismatches between connected pins, missing ESD/TVS on external connectors, polarity of polarized parts, and power-pin to rail voltage compatibility.
   - **Analog / power SPICE:** extract the subcircuit around the selected refs from the netlist, map parts to models (from a `models/` library, with vendor models preferred), and run scenarios: DC operating point, transient (startup, load step, input step), AC (filter or loop response), parameter sweeps, tolerance/Monte Carlo, and different input voltages or signals. The professor can ask for custom scenarios in plain English. Turn each one into an explicit, editable scenario spec and show it before running.
   - **Digital / interfaces:** a rule-based and calculated approach, not full HDL. Cover MCU pin-mux against datasheet alternate-function tables, I2C address conflicts and pull-up value against bus capacitance and speed, SPI chip-select uniqueness, UART TX/RX crossing, logic-level compatibility (VOH/VOL against VIH/VIL pulled from datasheets into JSON), boot-strap and reset pin states, and power-up sequencing as a simple discrete-event timeline simulation.
   - **PCB layout:** kicad-cli DRC; stackup extraction; controlled-impedance estimates (closed-form microstrip and stripline formulas, marked as approximations) for the declared impedance nets; diff-pair length and skew from track geometry; trace current capacity (IPC-2152); a via and return-path sanity check for high-speed nets; and a power and thermal budget per rail from datasheet currents, regulator dropout and dissipation.
5. **Report after every verification.** Each report covers scope, inputs (files and git hash), method, the exact scenarios and stimuli, models used, assumptions, results with plots, PASS/FAIL/NEEDS-REVIEW, evidence labels and citations, and recommended fixes. Export to PDF, and keep a list of all past reports.
6. **Professor workflow.** He can Accept / Reject / Comment on each finding. A dashboard shows the verification coverage matrix (blocks × check types) with its status. Add an "export review summary" that rolls up all findings.
7. **Design versions.** Re-ingest when I update the design, and show what changed and which earlier findings are affected.

## Tests (required)
- Unit tests for the parsers, graph builder, every rule and every calculator.
- **Mutation tests:** a script copies the design and injects known bugs (remove a decoupling cap, swap UART TX/RX, change a pull-up to 100k, duplicate an I2C address, break a power net, narrow a high-current trace). The verification engine must catch each one. Report the catch rate.
- SPICE sanity tests on textbook circuits with known answers (RC filter corner, divider, LDO dropout).
- A RAG eval set of about 30 Q&A pairs built from the docs, checked for citation correctness.

## Phases: stop after each one for my review
- **Phase 0, discovery (no app code yet):** inventory `design/` and `docs/`; run kicad-cli ERC/DRC once and summarize the output; write the first board summary and block map in `docs-generated/design-overview.md`; list which SPICE models are missing; propose the data schemas. Ask me to confirm the board description.
- **Phase 1:** ingest pipeline, knowledge graph, document search (RAG) with citations, the **MCP server with the read-only tools** (`design_overview`, `get_block`, `get_component`, `get_net`, `trace_path`, `search_docs`, `list_checks`, `get_check`), token auth, the web UI shell with KiCanvas highlighting and the findings feed, and CONNECTOR-SETUP.md. Running locally in Docker Compose. Test it with the MCP Inspector locally. For a test from my own Claude app, the tunnel and the `review.zdime.in/mcp` route can be pulled forward into this phase.
- **Phase 2:** verification engine with ERC/schematic rules, the report generator, and mutation tests.
- **Phase 3:** SPICE simulation, scenario specs and the model library.
- **Phase 4:** digital/interface checks and the sequencing simulation.
- **Phase 5:** PCB layout checks and the power/thermal budget.
- **Phase 6:** image upload and graph matching.
- **Phase 7:** auth, the Cloudflare Tunnel on my Mac, the professor review workflow, the coverage dashboard, the backup/restore/smoke-test scripts and MIGRATION.md. (Password login and the tunnel can be pulled forward to Phase 1 if I ask, so the professor can start early.)

## Working rules
- Keep a `CLAUDE.md` with the architecture, commands and decisions, and update it every phase.
- Put secrets in `.env` (DB password, session secret, MCP token pepper and so on); never commit them. There is no Anthropic API key.
- Commit at each working milestone, and keep a short `CHANGELOG.md` with the newest entries at the top.
- When a part has no SPICE model, don't fake one silently. Use a behavioral model, flag it in the UI and in the report, and add it to a "models needed" list.
- Ask me before adding paid services or choices that are hard to reverse.

Start with **Phase 0** only.
