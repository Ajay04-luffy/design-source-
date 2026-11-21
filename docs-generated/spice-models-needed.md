# SPICE models needed (Phase 0)

There are no models in the project yet. Put the vendor files in `data/models/<MPN>/` and keep the licence text beside each one. Until a vendor model is present, a simulation uses the stand-in listed below and is labelled **BEHAVIORAL**, with a warning in the UI and the report.

"Vendor source" says where makers normally publish models. It has not been checked part by part: confirm each one and its licence when you download it.

## Priority 1: power path (checks PWR-*, GSP-*)

| Part | Refs | Simulations | Vendor source (typical) | Stand-in until then |
|---|---|---|---|---|
| TPS2493 hot-swap | U2, U4 | inrush/slow start, 20 A breaker trip, OV/UV thresholds, timer fault | TI product page → Design tools (PSpice/TINA transient model) | Behavioral: comparator thresholds from the divider, a gate current source, and a timer cap |
| IPB033N10N5LF | Q3, Q6 | Hot-swap FET SOA during inrush | Infineon OptiMOS simulation-model zip (L1/L3) | Level-1 NMOS with Rds(on), Ciss/Crss and Vth from the datasheet |
| LM74700-Q1 ideal diode | U1, U3 | Reverse polarity, back-feed blocking | TI (PSpice) | Ideal diode plus a gate-drive switch |
| NTMFS5C670NL | Q1, Q2 (+Q89–91, Q101) | Ideal-diode / heater / CAN switches | onsemi product page (SPICE) | Level-1 NMOS |
| BSC070N10NS5 | Q4, Q5, Q8, Q9–Q88 | Brake clamp, motor bridge switching | Infineon OptiMOS model zip | Level-1 NMOS |
| TPS54560 buck | U7, U8, U9, U13 | Startup, load step, loop (AC) for +12V/+5V/+5V_CM5/+12V_GATE | TI (PSpice average/transient) | Averaged buck model (state-space, from the datasheet's gm/gain) |
| TPS62933 buck | U10 | +3V3 startup, load step, diode-OR with VBUS | TI (PSpice) | Averaged buck |
| LM74502 | U26, U36 | +24V_HTR / +24V_CAN switch on SAFE_OK, turn-on dv/dt | TI (PSpice) | Behavioral gate switch |
| TL431 | U5 | Brake-clamp threshold (53.6 V) | TI / generic TL431 models (widely available) | Built-in behavioral shunt reference |
| LM393 | U6 | Brake comparator, hysteresis | TI / onsemi macromodel | Behavioral comparator |
| MMBTA06 | Q7 | Brake 12 V drive | onsemi / Nexperia (Gummel-Poon `.model`) | Generic NPN `.model` from datasheet hFE/Vce(sat) |
| SMBJ33CA / SMCJ33CA TVS | D23, D4 (+series) | Input surge clamp | Littelfuse / vendor | Zener-pair behavioral clamp at Vbr |
| SS14/SS36/SS210/PDS760, 1N4148W, BAT54S, BZT52C12 | various | Diode-OR, freewheel, clamps | Vendors publish `.model` lines | Generic diode `.model` from Vf/Is |
| FXL1040 / FXL0530 / SRN8040 inductors | L1–L5 | Buck ripple and saturation | Usually only datasheet L/DCR | Ideal L + DCR (no saturation, flagged) |
| Polyfuses SMD1812/2920/1206 | F5–F17 | Trip time (optional) | Littelfuse / vendor thermal models are rare | Resistor (no trip, flagged) |

## Priority 2: gate drive and drivers (DRV-*, SAF-*)

| Part | Refs | Simulations | Vendor source | Stand-in |
|---|---|---|---|---|
| UCC27524 | U27, U28 | Heater/SSR gate edge rate | TI (PSpice) | Behavioral buffer with rise/fall and Rout |
| TMC5160A | U14–U23 | Gate-driver timing, BBM, sense-resistor ranges | **No SPICE model from ADI/Trinamic is known.** Treat it as a calculator plus datasheet citations. | Behavioral gate driver (fixed drive current) for bridge ringing only |
| AO3400A, 2N7002 | Q92–Q100, Q102 | Fan PWM, level shift | Alpha & Omega / Nexperia / onsemi | Level-1 NMOS |

## Priority 3: signal and analog (TMP-*, CAN-*, USB-*)

| Part | Refs | Simulations | Vendor source | Stand-in |
|---|---|---|---|---|
| Thermistor dividers + RC | TH0–TH3 front end | ADC settle time, filter corner | Passive (no model needed) | Exact R/C (TOOL-level answer) |
| TCAN1044V | U35 | Bus edge (optional) | TI IBIS (not SPICE) | Not simulated: calculator for termination and stub |
| USBLC6-2, TPD4E05U06 | U37, U41–U45 | Capacitance loading on pairs | ST / TI (IBIS or SPICE) | Lumped C from the datasheet |
| 74LVC/AHCT logic | U24, U25, U29–U31, U34 | Not simulated: VOH/VOL vs VIH/VIL is a calculator | IBIS | none |
| MAX31856 | U32, U33 | Not simulated (digital); **the datasheet itself is missing** | none | none |

## Not simulated (calculator or human review instead)

These are the STM32H743, the CM5, USB2514B, FSUSB42, the EEPROM, connectors and crystals. They are covered by pin-mux, logic-level and power-budget calculators, plus datasheet citations.

**What to download first:** TPS2493, IPB033N10N5LF, LM74700-Q1, TPS54560, TPS62933 and BSC070N10NS5. These six cover the input chain and the rails, where most "Re-calculate" PWR checks sit.
