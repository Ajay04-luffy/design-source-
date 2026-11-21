# Printer mainboard: latest files (21 Nov 2026)

A 3D-printer mainboard with 10 TMC5160A motor drivers, an STM32H743 processor and a socket for a Raspberry Pi Compute Module 5 (CM5). The board has 8 layers and measures 338 x 220 mm. It is a closed design, and all files are the owner's.

**Status in one line:** the schematic is finished but needs an engineer's review. The board layout is about 99 % routed, with 16 connections still open. Nothing has been ordered. No manufacturing files have been made, and none should be until every item under "Pending" is closed.

## What each file is

| File | What it is | Open with |
|---|---|---|
| `hw/mainboard/*.kicad_sch` (22 sheets) | The schematic. Start at `mainboard.kicad_sch`, which holds the other 21 sheets: power, processor, 10 drivers, CM5, USB, CAN, fans, temperatures, safety and others. | KiCad 10 |
| `hw/mainboard/mainboard.kicad_pro` | Schematic project file. Open this one in KiCad. | KiCad 10 |
| `hw/mainboard/mainboard.kicad_sym`, `mainboard.pretty/`, `sym-lib-table`, `fp-lib-table` | Project symbol library, the 5 custom footprints, and the lists that tell KiCad where to find them. Keep them next to the schematic. | KiCad |
| `hw/mainboard/mainboard.net` | Connection list exported from the schematic (1,179 parts, 973 nets). | text / KiCad |
| `hw/v2/mainboard.kicad_pcb` | **The current board layout**: the best version, with 16 open links (md5 `29745840fc010f0708f78654151a818c`). | KiCad 10 |
| `hw/v2/mainboard.kicad_pro`, `mainboard.kicad_dru` | The board's project file and rule file. The rule check only works when these sit beside the board with the same name. | KiCad 10 |
| `hw/mainboard/partlist.json` | Every part: reference, value, footprint, LCSC code, maker part number. | any JSON viewer |
| `hw/mainboard/netlist.json` | Every net and the part pins on it. | JSON |
| `hw/gen/parts.json` | Part data the schematic was generated from: maker, part number, LCSC code. | JSON |
| `docs/schematic-reference/schematic-reference.json` | Full machine-readable description for the verification tool. It covers chip, pin, net, circuit and board level, the power tree, current rules, fast-signal pairs, open links and the checklist. | JSON |
| `docs/schematic-reference/Schematic-Reference.md` | The same content as readable text (2.3 MB). | text editor / Markdown viewer |
| `docs/Schematic-Validation-Manual.pdf` | Review manual for the schematic engineer: 111 checks over 79 pages, each with an ID (for example `CM5-08`). | PDF reader |
| `docs/Schematic-all-sheets.pdf` | All schematic sheets printed. | PDF reader |
| `.pcba-workflow/sourcing-lock.csv` | Parts buying list for 5 boards. Each row has part type, maker, part number, stock, price, JLCPCB part class, status, evidence and date. | spreadsheet |
| `docs/Board-Stackup.md` | Layer order and role of each layer, measured plane fills, track widths and rule classes. It also says what is missing for impedance and what the layout engineer must do. | text |
| `docs/datasheet-links.csv` | All 153 part types with references, maker, part number and LCSC page. Each LCSC page links the maker's datasheet. | spreadsheet |
| `hw/ref/cm5-datasheet.pdf` | Raspberry Pi CM5 datasheet (Raspberry Pi's document, for your own use only; do not republish). | PDF reader |
| `hw/ref/STM32H743IITx.xml`, `cm5_pins.json` | Processor pin data (from STM32CubeMX) and the CM5 connector pin list the schematic was built from. | text |
| `scripts/` | Helper scripts (Python, run with KiCad's own Python). See "Helper scripts" below. | text editor |

## Helper scripts (folder `scripts/`, same paths as in the project)

| Folder | What the scripts do |
|---|---|
| `hw/gen/` | **Schematic generator.** `build.py` writes all 22 sheets from the circuit files (`power.py`, `mcu.py`, `drivers.py`, `cm5.py`, `comms.py`, `periph.py`, `safety.py`). `pinmap.py` holds the processor pin plan. `check.py` and `check_pins.py` are the self-checks. |
| `hw/v2/tools/` | Board tools: placement, routing, pair router (`pairs.py`), and the checks: `iso2.py` (cut-off power), `hc_check.py` (copper width for current), `parity.py` (board vs schematic), `pairlen.py` (pair lengths). |
| `hw/pcb/` | First-round board tools, including `opens.py` (counts open links). |
| `hw/tools/` | Parts sourcing: `jlc.py` (live JLCPCB stock and price), `bom_unique.py`, `source_bom.py`, `write_lock.py`. |
| `docs/manual/` | Builds the validation manual PDF (`build_manual.py`, with the checks in `content.py`). |
| `docs/schematic-reference/build_reference.py` | Builds `Schematic-Reference.md` and `.json` from the schematic and board, and checks that nothing is missing. |
| `.pcba-workflow/regen_lock.py` | Rebuilds the sourcing lock quantities from the part list. |

How to run them:
- Use KiCad's Python, at `/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3`.
- Run them from the full project folder. They expect the project layout, and some data files that are not in this zip (work files of the routing rounds).
- They are a record of how the files were made. They are not a packaged tool.

## Datasheets and SPICE models: what is and is not included

- **Datasheets:** `docs/datasheets/` holds 76 datasheets.
  - They cover 76 of the 79 non-passive part types: chips, transistors, diodes, connectors, fuses, inductors, crystals and switches.
  - They were downloaded from LCSC's datasheet server on 21 Nov 2026, and each was checked to be a real PDF.
  - `docs/datasheets/INDEX.csv` maps each file to its board references, maker, part number, source link and check result.
  - **Checked on 22 Nov 2026 that each file is the right part's datasheet.** The text of every PDF was searched for its part number. Drawings with no searchable text were opened and read by eye.
    - **45 match the exact part number.**
    - **31 match the part's series.** The document covers the family, and the full ordering code is not printed in it. For example: JST XH connectors, Littelfuse 0451 fuses, KT-0603 LEDs (each colour checked), STM32H743xI, and packing suffixes such as `/TR13` or `,215`.
    - All 76 are the right part or its series, and none is a wrong part.
  - **Open points found by the check:**
    - **Y1 / Y2 crystals** (X322525MMB4SI 25 MHz, X322524MOB4SI 24 MHz): LCSC has only the YXC YSX321SL series sheet (3225 size). The frequency, load capacitance and part-number decoding are not in it. Ask YXC for the exact part sheet before order.
    - **Fuses F3 / F12** (Littelfuse 0451008 / 0451005): the series sheet is correct. The 8 A and 5 A rating rows were not read.
    - **J4 box header:** the sourcing lock describes it as "2×5 pin", but its part number (2.54-2*7P) and the board footprint are 2×7 (14 pin). Confirm which one is meant before order.
  - The CM5 datasheet is in `hw/ref/`.
  - **Not available from LCSC (get them from the maker):**
    - MAX31856MUD+T, thermocouple chip U32/U33 (Analog Devices);
    - Molex 43045-0412, Micro-Fit connectors J5-J14 and J53;
    - Molex 67643-0910, USB-A J55/J56.
  - Resistors and capacitors (74 types) have no PDFs here. `docs/datasheet-links.csv` lists their LCSC pages.
  - All datasheets are the makers' copyright: use them for your own work, do not republish them.
- **SPICE models:** none exist in the project, and no simulation was ever run.
  - Makers publish models for some parts, for example TI for the TPS2493, and some makers for MOSFETs.
  - These come from the makers' websites under their own licence terms. Some forbid passing them on.
  - Get them per part when a simulation is planned, and check each licence first.

## What is done

- Schematic for all functions, generated by a script and checked by the rule check (ERC). It is frozen: no changes until the engineer's review.
- Validation manual (111 checks) and the detailed schematic reference. Both are checked against the schematic: every part, pin and net is present.
- Board placement of all 1,179 parts, and routing on 8 layers. Measured on the saved board:
  - 0 rule errors
  - 0 power groups cut off
  - 0 vias inside solder pads
  - board matches the schematic
  - high-current copper widths pass
- Sourcing: 153 part types. 146 are PASS and 7 are under review (USER_REVIEW). The estimated parts cost for 5 boards is $1,140.69 (JLCPCB catalog, parts only: no board, assembly or shipping).

## What is pending

1. **16 open links on the board.**
   - 13 are in the CM5 / USB / HDMI corner.
   - The other 3 are the CM5_3V3 test point TP14, the heater thermistor TH3, and BRK_12V.
   - Routing was stopped by the owner on 21 Nov. The full list is in `Schematic-Reference.md`, section 10.
2. **Fast signal pairs** (USB, HDMI, camera, display):
   - Most of them are routed as two separate tracks, not as true pairs.
   - Their length matching is not done.
3. **HDMI protection chips U43/U44** (manual check `CM5-08`):
   - 4 pads on each have no net, so the HDMI pairs cannot pass through them.
   - This needs a schematic decision before that corner can be finished.
4. **Camera and display supply** (manual check `CM5-09`):
   - They draw up to about 1 A from the CM5's 3.3 V output.
   - The CM5's limit is believed to be lower but is not confirmed.
5. **Sourcing**, 7 rows under review:
   - Lifecycle (still in production?) is unknown for 6 new part types.
   - The pins of the hot-swap controller U2/U4 (TPS2493PWR) are not yet compared with its datasheet.
   - Power transistor Q3/Q6 (IPB033N10N5LF): the catalog says TO-263-3 but the footprint is TO-263-2. This is probably the same part with the middle pin cut, but that is not confirmed.
   - The FPC connector J62/J63 is under review from earlier.
   - The other 146 rows have stock and prices from 11 Nov, which must be refreshed before any order.
6. **Open owner question:** is the board's top edge free in the enclosure for the display ribbon cable?
7. **Footprint fix** for the buzzer BZ1 before manufacturing.
8. **Board stackup and impedance:**
   - The board file has no stackup table (no dielectric thicknesses or Er).
   - So pair impedance cannot be calculated yet. See `docs/Board-Stackup.md`.
9. **Datasheets still missing or incomplete:**
   - MAX31856MUD+T (U32/U33, Analog Devices);
   - Molex 43045-0412 (J5-J14, J53);
   - Molex 67643-0910 (J55/J56);
   - exact-part sheets for crystals Y1/Y2;
   - the 2×5 vs 2×7 question for J4.

   Details are under "Datasheets" below.
10. **Manufacturing files** (Gerbers, drill files, assembly lists): not made, on purpose, until 1-9 are closed.

## What needs verification by people (no tool can prove it)

- **Schematic engineer:** go through all 111 checks in the validation manual, including the 2 added on 21 Nov (`CM5-08`, `CM5-09`). Any part or schematic change means layout changes.
- **Layout engineer, or measure on a prototype:**
  - signal quality of USB, HDMI, camera and display (the trace impedance is not set anywhere yet);
  - ringing at the motor driver bridges;
  - temperatures and current capacity. These are calculated only, assuming 1 oz copper.
- **Before ordering:**
  - live stock and price refresh;
  - the fabricator's limits against a real quote;
  - datasheet check of U2/U4 and Q3/Q6;
  - lifecycle of the new parts.

## How the numbers were measured

- Open links and rule errors: `kicad-cli pcb drc` on `hw/v2/mainboard.kicad_pcb` with its own rule file.
- Board vs schematic: the project's `parity.py`.
- Copper widths: `hc_check.py`.
- Prices: the JLCPCB public catalog on 21 Nov 2026 (6 new rows) and 11 Nov 2026 (the rest). These change daily.
