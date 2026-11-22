# Documents needed

Documents the owner should add to the design package. Until each is present, the results that depend on it stay
NEEDS-REVIEW (or BLOCKED), and the tools say which document is missing. Put datasheets in
`design-source/docs/datasheets/` with an `INDEX.csv` row, and standards in `design-source/docs/` (UM10204 is `docs/UM10204.pdf`).

| Document | Unblocks | Where it is used now |
|---|---|---|
| **IPC-2152 current-capacity charts** (or the fab's own table) | `track_current` against an external requirement | Widths are checked against the design's own current table (a design note): never PASS |
| **Fab stackup** (copper weights, dielectric heights) | Impedance (CM5-12), inner-layer derating in `track_current` | BLOCKED / ESTIMATE (1 oz outer, 0.5 oz inner) |
| **Sense resistor LR2512-21R0025F4** (2.5 mΩ 2512, R1/R17) | PWR-05 dissipation statement, PWR-06 | Uncovered statement |
| **Brake resistor RPL-12K10R0FT** (pulse energy) | PWR-17 | Human review |
| **TMC sense resistors** (0.05 Ω, 2 W) | DRV-05 loss statement | Human review |
| **Searchable datasheets** for the 9 image-only PDFs (incl. Y1/Y2 crystal, USBLC6-2, J4) | MCU-06 crystal load/ESR, pin checks for those parts | `no_searchable_text`: nothing can be cited |
| **Vendor SPICE models** (see `docs-generated/spice-models-needed.md`) | Phase 3 simulations labelled VENDOR instead of BEHAVIORAL | Phase 3 |

## Received (23 Nov 2026)

| Document | Filed as | What it changed |
|---|---|---|
| NXP UM10204 Rev. 4, I²C-bus specification | `docs/UM10204.pdf` (vendor document; licensed, excerpts only) | `i2c_pullup` cites Table 10 (tr ≤ 1000 / 300 / 120 ns, p.48) and the 0.8473 × RC formula (p.55). The bus mode (firmware) remains an estimate, so a PASS needs a 30 % margin. Mutation 3 (100k pull-up) is now a FAIL. |
| MAX31856 datasheet (U32, U33) | `docs/datasheets/U32_MAX31856MUD-T_C2653162.pdf` | TMP-05 pin table: all 14 pins match, but the pinout page labels the package only "TSSOP" without the pin count, so the strict package rule keeps it NEEDS-REVIEW. |
| Molex 43045-0412 product summary (J5–J14, J53) | `docs/datasheets/J5_430450412_C277721.pdf` | Ratings only (8.5 A per contact, 600 V, −40 to +105 °C); no drawing. Searchable; not yet used by a rule. |
| Molex 67643-0910 product summary (J55, J56) | `docs/datasheets/J55_676430910_C2798029.pdf` | Ratings only (1.5 A per contact, 30 V DC, −40 to +85 °C); no drawing. Searchable; not yet used by a rule. |

Still useful: the Molex **sales drawings** (430450412_sd.pdf, 67643 drawing) for footprint checks.
