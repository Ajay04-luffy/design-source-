# Documents needed

Documents the owner should add to the design package. Until each is present, the results that depend on it stay
NEEDS-REVIEW (or BLOCKED), and the tools say which document is missing. Put datasheets in
`design-source/docs/datasheets/` with an `INDEX.csv` row, and standards in `design-source/docs/standards/`.

| Document | Unblocks | Where it is used now |
|---|---|---|
| **NXP UM10204, I²C-bus specification** (rise-time limits per bus mode) | `i2c_pullup` PASS on every I²C bus (I2C_SDA/SCL, DSI_SDA/SCL, CAM, HDMI) | The 300 ns Fast-mode limit is an uncited requirement: NEEDS-REVIEW |
| **IPC-2152 current-capacity charts** (or the fab's own table) | `track_current` against an external requirement | Widths are checked against the design's own current table (a design note): never PASS |
| **Fab stackup** (copper weights, dielectric heights) | Impedance (CM5-12), inner-layer derating in `track_current` | BLOCKED / ESTIMATE (1 oz outer, 0.5 oz inner) |
| **Sense resistor LR2512-21R0025F4** (2.5 mΩ 2512, R1/R17) | PWR-05 dissipation statement, PWR-06 | Uncovered statement |
| **Brake resistor RPL-12K10R0FT** (pulse energy) | PWR-17 | Human review |
| **TMC sense resistors** (0.05 Ω, 2 W) | DRV-05 loss statement | Human review |
| **MAX31856 datasheet** (U32, U33) | TMP-05 pin table | Missing (INDEX: not available from LCSC): NEEDS-REVIEW |
| **Searchable datasheets** for the 9 image-only PDFs (incl. Y1/Y2 crystal, USBLC6-2, J4) | MCU-06 crystal load/ESR, pin checks for those parts | `no_searchable_text`: nothing can be cited |
| **Vendor SPICE models** (see `docs-generated/spice-models-needed.md`) | Phase 3 simulations labelled VENDOR instead of BEHAVIORAL | Phase 3 |
