# Design overview: 3D-printer mainboard rev A (Phase 0)

Generated 22 Nov 2026 by the Phase 0 discovery, from `design-source/` at commit `e265ce0`. All numbers here come from `scripts/phase0/inventory.py`, `scripts/phase0/blockmap.py` and kicad-cli 10.0.8, and can be reproduced by re-running them. The raw outputs are in `data/phase0/`, which is gitignored.

## 1. Board summary (please confirm)

- **What it is.** A 3D-printer mainboard. 10 TMC5160A stepper drivers (external MOSFET bridges, 8 × BSC070N10NS5 per channel). An STM32H743IIT6 MCU. A Raspberry Pi CM5 socket (2 × DF40 100-pin), with HDMI, a CSI camera and a DSI display.
- **Supplies.** Two separate inputs:
  - VIN 24 V feeds logic, heaters, fans and the toolhead.
  - VMOT 24–48 V feeds only the motor bridges.
  - Each input has the same chain: fuse → LM74700 ideal diode → TPS2493 hot-swap.
- **Rails.** +12 V, +5 V and +5V_CM5 come from TPS54560 bucks. +3V3 comes from a TPS62933, diode-ORed with USB-C VBUS. +12V_GATE comes from VMOT through a TPS54560. +24V_HTR and +24V_CAN are switched by LM74502s under the safety chain. CM5_3V3 is supplied by the module.
- **Board.** 8 copper layers, 1.6 mm thick, 338.1 × 220.1 mm. Layer roles: F / In1 GND / In2 / In3 / In4 split power / In5 / In6 GND / B. The file has **no stackup (dielectric) data**.
- **Size.** 1,179 parts and 1,187 footprints (the extra 8 are the mounting holes H1–H8). 973 nets, of which 802 are connected (≥ 2 pins). 3,914 pins. 22 sheets. 111 manual checks.
- **Status.** The schematic is frozen and not yet reviewed. The layout is about 99 % routed, with **16 open links**. Nothing has been fabricated.

## 2. Ingest cross-validation (TOOL-VERIFIED: inventory.py)

| Check | Result |
|---|---|
| md5 of the 14 files in `meta.sources` | 13 match. `hw/mainboard/erc.rpt` is not in the repo (expected; ERC was regenerated below). |
| Board path | `meta.sources` and `board.file` name it `hw/v2/fallback/best16.kicad_*`, but the repo has `hw/v2/mainboard.kicad_*`. The md5s are identical, so this is only a rename. Logged as info finding ING-PATH. |
| Refdes sets | Identical across mainboard.net, the 22 .kicad_sch files, partlist.json and schematic-reference.json (1,179 each). |
| PCB vs schematic refdes | The PCB has 8 extra footprints, H1–H8, as expected. |
| Value / footprint per ref | net = sch = partlist = pcb for all 1,179 parts. 0 mismatches. |
| LCSC / MPN fields | schematic-reference.json = partlist.json for all parts. |
| partlist.json pin→net vs mainboard.net | 0 mismatches. |
| netlist.json vs mainboard.net (connected nets, ignoring #FLG/#PWR) | Identical: 802 names, same members. |
| PCB pad nets vs schematic | 0 conflicts. The 171 pads with no net are all schematic no-connect pins. |
| meta.counts | All recomputed counts match. |
| Datasheets | 76 PDFs = 76 INDEX rows: 45 exact-part matches and 31 series matches. 3 MISSING: MAX31856MUD+T (U32/U33), Molex 43045-0412 (J5–J14, J53), Molex 67643-0910 (J55/J56). |
| Sourcing lock | 153 rows: 146 PASS and 7 USER_REVIEW (D2/D7, J62/J63, Q3/Q6, R1/R17, R20, R21, U2/U4). Every row has a datasheet_url. |

**Note.** `mainboard.net` records an absolute Mac scratch path as its source. This is only cosmetic, and the app will ignore it.

## 3. ERC (TOOL-VERIFIED: `kicad-cli sch erc --severity-all`, KiCad 10.0.8)

**4 warnings and 0 errors.**

- All 4 are `lib_symbol_mismatch`: Q7 MMBTA06 once, and U6 LM393 three times (one per unit). The embedded symbols differ from the library copies on this machine. That needs a quick pin-number look against PWR checks, but it is not a connectivity error.
- The project's `.kicad_pro` disables four ERC checks: `single_global_label`, `four_way_junction`, `simulation_model_issue` and `footprint_filter`. **Finding P0-ERC-1:** turning off `single_global_label` hides labels that appear only once (likely typos or dangling nets). The Phase 2 rule engine re-checks this independently.

## 4. DRC (TOOL-VERIFIED: `kicad-cli pcb drc --severity-all --schematic-parity`)

- **16 unconnected items** (errors). These match the 16 open links in the README:
  - CM5 / USB / HDMI / CSI / DSI corner: CAM_D2N, CAM_SDA, DSI_D0N, DSI_D1N, DSI_D2P, DSI_D3N, DSI_D3P, CM5_USB_DP, USBA1_DP, USBA2_DP and HDMI_HPD.
  - CM5_3V3 at J57 pad 78: 2 links.
  - TH3 at U11, BRK_12V at Q7, and +5V at D78 pad 2 to the "hc +5V" zone.
  - The README names TP14 (CM5_3V3) among the last 3. DRC instead reports CM5_3V3 at J57 pad 78, and +5V at D78 is not named in the README. The count of 16 agrees.
- **268 warnings:**
  - 199 `track_dangling` and 69 `via_dangling`, over 138 nets. The worst are GND (36), +3V3 (18) and TMC_SCK/MOSI/MISO (11 each).
  - They are leftover routing stubs, mostly on In3/In2/F.Cu. These are not errors, but they act as antennas and stubs on SPI, so they are worth a clean-up pass.
- **Schematic parity: 301 warnings, all benign or cosmetic.** Parity only works when the schematic sits beside the board, so the app will run it from a temporary side-by-side copy.
  - 171 `net_conflict`: PCB pads with no net where the schematic has `unconnected-(…)`. These are no-connect pins, including **U43/U44 pads 6, 7, 9 and 10 → CM5-08**.
  - 91 `footprint_symbol_field_mismatch`: the 'Note' field is missing on the footprint.
  - 31 `footprint_symbol_mismatch`: the TP exclude-from-BOM flag differs.
  - 8 `extra_footprint`: H1–H8.
- The board's .kicad_pro disables 12 DRC checks, including `silk_*`, `missing_courtyard`, `lib_footprint_mismatch` and `lib_footprint_issues`. **Finding P0-DRC-1:** with `lib_footprint_mismatch` off, a footprint that differs from its library copy (for example BZ1, or Q3/Q6 TO-263-2) goes unreported. Phase 5 re-enables these checks in its own run.

## 5. Block map

The blocks come from `schematic-reference.json → circuits` (12 circuits, which are the manual's chapters), with parts assigned by sheet. "Rails" are power-class nets that touch the block. "Interfaces" are signal nets shared with another block (GND is excluded). The checks are the manual IDs for that block, giving 111 in total.

| # | Block | Sheets | Parts | Main ICs / switches | Rails | Interfaces (signal nets shared with) | Checks |
|---|---|---|---|---|---|---|---|
| 4 | **power**: Power input, protection and rails | power | 187 | NTMFS5C670NLT1G (Q1,Q2); IPB033N10N5LF (Q3,Q6); BSC070N10NS5 (Q4,Q5,Q8); MMBTA06 (Q7); LM74700QDBVRQ1 (U1,U3); TPS2493PWR (U2,U4); TL431 2.495V (U5); LM393 (U6); TPS54560DDAR (U7,U8,U9); TPS62933DRLR (U10) | +12V, +24V, +3V3, +5V, +5V_CM5, V3IN, VBUS_C, VIN_F, VIN_GATE, VIN_P, VIN_RAW, VIN_S, VIN_SENSE, VIN_VCAP, VMOT, VMOT_BLEED, VMOT_F, VMOT_GATE, VMOT_P, VMOT_RAW, VMOT_S, VMOT_SENSE, VMOT_VCAP | **mcu**: 6 (BRAKE_ACTIVE, FLT_VIN, FLT_VMOT, IMON_VIN…) | PWR-01…PWR-30 (30) |
| 5 | **mcu**: MCU core (STM32H743IIT6) | mcu | 71 | STM32H743IIT6 (U11); 24C32 SOIC-8 (U12) | +12V, +12V_GATE, +24V, +24V_HTR, +3V3, +5V, +5V_CM5, CM5_3V3, VDDA, VIN_SENSE, VMOT, VMOT_SENSE | **can**: 3 (CAN_RX, CAN_TX, ESTOP_OK); **cm5**: 4 (BOOT0, MCU_RX_CM5, MCU_TX_CM5, NRST); **drv**: 43 (M10_CS, M10_DIAG, M10_DIR, M10_STEP…); **fans**: 12 (FAN1, FAN2, FAN3, FAN4…); **inputs**: 17 (BLT_SERVO, BLT_SIG, ES1, ES2…); **misc**: 16 (ACCEL_CS, BEEPER, NRST, RGB…); **power**: 6 (BRAKE_ACTIVE, FLT_VIN, FLT_VMOT, IMON_VIN…); **safety**: 18 (BED_SSR, CHAMBER_SSR, ESTOP_OK, ESTOP_SENSE…); **temps**: 9 (SPI2_MISO, SPI2_MOSI, SPI2_SCK, TC1_CS…); **usb**: 2 (USB_MCU_DM, USB_MCU_DP) | MCU-01…MCU-09 (9) |
| 6 | **drvpwr**: Driver gate supply (+12V_GATE from VMOT) | drvpwr | 18 | TPS54560DDAR (U13) | +12V_GATE, VMOT |  | GSP-01…GSP-05 (5) |
| 7 | **drv**: Stepper driver channel (TMC5160A + 8 MOSFETs), 10 identical channels | drv1, drv2, drv3, drv4, drv5, drv6, drv7, drv8, drv9, drv10 | 500 | BSC070N10NS5 (Q9…Q88 ×80); TMC5160A-TA-T (U14…U23 ×10) | +12V_GATE, +3V3, M10_5V, M10_VCC, M10_VG, M1_5V, M1_VCC, M1_VG, M2_5V, M2_VCC, M2_VG, M3_5V, M3_VCC, M3_VG, M4_5V, M4_VCC, M4_VG, M5_5V, M5_VCC, M5_VG, M6_5V, M6_VCC, M6_VG, M7_5V, M7_VCC, M7_VG, M8_5V, M8_VCC, M8_VG, M9_5V, M9_VCC, M9_VG, VMOT | **mcu**: 43 (M10_CS, M10_DIAG, M10_DIR, M10_STEP…); **safety**: 10 (M10_ENN, M1_ENN, M2_ENN, M3_ENN…) | DRV-01…DRV-13 (13) |
| 8 | **safety**: Safety chain, heaters, SSR outputs, driver enable gating | safety | 76 | NTMFS5C670NLT1G (Q89,Q90,Q91); 2N7002 (Q92,Q93); 74LVC1G08 (U24); 74LVC1G04 (U25); LM74502DDFR (U26); UCC27524D (U27,U28); 74LVC32APW (U29,U30,U31) | +12V, +24V, +24V_HTR, +3V3 | **can**: 1 (ESTOP_OK); **drv**: 10 (M10_ENN, M1_ENN, M2_ENN, M3_ENN…); **mcu**: 18 (BED_SSR, CHAMBER_SSR, ESTOP_OK, ESTOP_SENSE…) | SAF-01…SAF-09 (9) |
| 9 | **fans**: Fans (6 PWM outputs with tachometer input, 1 always-on) | fans | 69 | AO3400A (Q94…Q99 ×6) | +12V, +12V_FAN, +3V3 | **mcu**: 12 (FAN1, FAN2, FAN3, FAN4…) | FAN-01…FAN-04 (4) |
| 10 | **inputs**: Endstops, filament sensors, probes | inputs | 89 |  | +24V, +24V_IO, +3V3, +5V, +5V_IO | **mcu**: 17 (BLT_SERVO, BLT_SIG, ES1, ES2…) | INP-01…INP-05 (5) |
| 11 | **temps**: Temperature inputs (4 thermistor / PT1000, 2 thermocouple) | temps | 42 | MAX31856MUD+T (U32,U33) | +3V3, VDDA | **mcu**: 9 (SPI2_MISO, SPI2_MOSI, SPI2_SCK, TC1_CS…); **misc**: 3 (SPI2_MISO, SPI2_MOSI, SPI2_SCK) | TMP-01…TMP-07 (7) |
| 12 | **misc**: microSD, RGB LED output, beeper, accelerometer header, serial TFT port | misc | 33 | AO3400A (Q100); 74AHCT1G125 (U34) | +3V3, +5V, +5V_IO, +5V_RGB, +5V_TFT | **cm5**: 1 (NRST); **mcu**: 16 (ACCEL_CS, BEEPER, NRST, RGB…); **temps**: 3 (SPI2_MISO, SPI2_MOSI, SPI2_SCK) | MSC-01…MSC-05 (5) |
| 13 | **can**: CAN-FD toolhead port | can | 16 | NTMFS5C670NLT1G (Q101); TCAN1044VDRQ1 (U35); LM74502DDFR (U36) | +24V, +24V_CAN, +24V_CAN_SW, +3V3, +5V | **mcu**: 3 (CAN_RX, CAN_TX, ESTOP_OK); **safety**: 1 (ESTOP_OK) | CAN-01…CAN-05 (5) |
| 14 | **usb**: USB-C, multiplexers, hub, USB-A ports | usb | 42 | USBLC6-2SC6 (U37,U41,U42); FSUSB42MUX (U38,U39); USB2514B-AEZC (U40) | +3V3, +5V, CM5_3V3, USBA1_VBUS, USBA2_VBUS, VBUS_C | **cm5**: 4 (CM5_OTG_DM, CM5_OTG_DP, CM5_USB_DM, CM5_USB_DP); **mcu**: 2 (USB_MCU_DM, USB_MCU_DP) | USB-01…USB-07 (7) |
| 15 | **cm5**: Compute Module 5 socket, HDMI, camera and display connectors | cm5 | 36 | 2N7002 (Q102); TPD4E05U06DQAR (U43,U44,U45) | +5V, +5V_CM5, CM5_3V3, HDMI_5V, HDMI_5V_D | **mcu**: 4 (BOOT0, MCU_RX_CM5, MCU_TX_CM5, NRST); **misc**: 1 (NRST); **usb**: 4 (CM5_OTG_DM, CM5_OTG_DP, CM5_USB_DM, CM5_USB_DP) | CM5-01…CM5-12 (12) |

**Mapping for the app's generic block types:**
- power tree = power + drvpwr
- MCU = mcu
- motor drive = drv
- protection/safety = safety (plus the input chains in power)
- sensors = temps + inputs
- comms = can + usb
- processor = cm5
- connectors / misc = misc + fans
- Memory sits inside existing blocks: the EEPROM U12 is in mcu, and the microSD is in misc.

**Check types (111):**
- 39 are "Reviewer to decide". These go to HUMAN-REVIEW, with evidence gathered in advance.
- 37 are "Re-calculate". These become calculators.
- 30 are "Compare with datasheet". These use pin and parameter extraction plus a citation.
- 5 are "Measure on prototype". These stay HUMAN-REVIEW, marked as not provable before hardware.

## 6. Pre-loaded findings (shown on the dashboard from day one)

| ID | Item | Check ID | Evidence today |
|---|---|---|---|
| KO-01 | 16 open links (list in §4) | none (layout) | TOOL-VERIFIED: DRC |
| KO-02 | HDMI ESD U43/U44: pads 6/7/9/10 have no net, so the pairs can't flow through | CM5-08 | TOOL-VERIFIED: DRC parity; DATASHEET: TPD4E05U06 (exact match) |
| KO-03 | CM5_3V3 camera/display load is up to ~1 A through F16/F17, against an unconfirmed CM5 limit | CM5-09 | CM5 datasheet (hw/ref), to be cited |
| KO-04 | Q3/Q6 IPB033N10N5LF: the catalog says TO-263-3, the footprint is TO-263-2 | PWR-* (hot-swap FET) | Sourcing lock USER_REVIEW; datasheet exact match |
| KO-05 | U2/U4 TPS2493 pinout not yet compared with the datasheet | PWR-04 | Sourcing lock USER_REVIEW; datasheet exact match |
| KO-06 | BZ1 footprint needs a fix before fab | MSC-* (beeper) | README |
| KO-07 | J4 box header: the lock says 2×5, but the MPN and footprint are 2×7 | none | Sourcing lock vs INDEX/footprint |
| KO-08 | Y1/Y2 crystals: only a series sheet exists (no frequency, CL or ordering-code decode) | MCU-* / USB-* | INDEX check = series |
| KO-09 | F3/F12 (0451008 / 0451005): the 8 A / 5 A rating rows have not been read | PWR-* | INDEX check = series |
| KO-10 | 3 datasheets missing: MAX31856, Molex 43045-0412, Molex 67643-0910 | TMP-*, etc. | INDEX = MISSING |
| KO-11 | No stackup in the .kicad_pcb, so all impedance numbers are BLOCKED until data/stackup.yaml exists | none | TOOL-VERIFIED: board file |
| KO-12 | Fast pairs routed as separate tracks, length matching not done | none | README; checked again in Phase 5 |
| KO-13 | 6 parts have lifecycle "unknown" in the sourcing lock | none | Sourcing lock |
| P0-ERC-1, P0-DRC-1 | Suppressed ERC/DRC checks (§3, §4) | none | Project files |

Some rows say `PWR-*`, `MSC-*` and so on. That means the exact check ID is assigned when the Phase 2 ingest matches the check text to the refdes. Today, only CM5-08, CM5-09 and PWR-04 are matched exactly.

## 7. Viewer and tooling check

- **KiCanvas** (kicanvas.org build): it **renders the KiCad 10 board and the schematic sheets**, tested headless with a screenshot. It logs 179 parser warnings for the new KiCad 10 zone `placement` token and skips that token, which has no visible effect. **Decision: use KiCanvas.** kicad-cli SVG export is kept only for reports.
- **Native tools:** kicad-cli 10.0.8 and ngspice-47 on the Mac. ERC takes about 6 s and DRC with parity about 45 s.
- **Docker images (TOOL-VERIFIED: `docker buildx`, Docker Desktop 29.9.3 on an Apple Silicon Mac):**
  - The official `kicad/kicad:10.0.8` image is **amd64 only**, so it is not usable on Apple Silicon without emulation.
  - **Decision: base image `ubuntu:24.04` + `ppa:kicad/kicad-10.0-releases` + `ngspice` (universe).** Probe: `docker/phase0-archtest/Dockerfile`.
  - Results on both platforms:

    | | linux/arm64 (native) | linux/amd64 (emulated) |
    |---|---|---|
    | kicad-cli | 10.0.8 | 10.0.8 |
    | ngspice | 42 | 42 |
    | ERC on the design | 4 lib_symbol_mismatch (same as the Mac) | same |
    | DRC + parity | 268 / 16 unconnected / 301 parity (same as the Mac) | same |
    | RC low-pass corner (1 kΩ, 1 µF) | 159.15 Hz (theory: 159.15 Hz) | same |
  - Two lessons for the real image:
    1. There is no `kicad-cli` package in the PPA. Install `kicad` (headless use works) plus `kicad-symbols` and `kicad-footprints`.
    2. A fresh install has no global library tables, and ERC then reports 3,340 bogus missing-library errors. Copy `/usr/share/kicad/template/*-lib-table` into `~/.config/kicad/10.0/`.
  - In batch mode, ngspice needs `.control … .endc` for `meas`. A bare `.meas` with no `.save` reports "no data saved".
  - The container has ngspice 42 and the Mac has 47. The app records the ngspice version on every ToolRun.
