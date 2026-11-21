# Board stackup: hw/v2/mainboard.kicad_pcb (md5 29745840fc010f0708f78654151a818c)

Read from the board file on 21 Nov 2026.

## Measured from the board file

- 8 copper layers, total board thickness 1.6 mm.
- Track widths in use, by number of track pieces:
  - 0.15 mm: 27,610 (signals and fast pairs)
  - 0.25 mm: 1,975
  - 0.3 mm: 1,267
  - 1.2 mm: 662
  - 2.0 mm: 122
  - 2.5 mm: 80
- Rule classes, from `mainboard.kicad_pro`:

  | Class | Track width | Pair width | Pair gap |
  |---|---|---|---|
  | Default | 0.15 mm | 0.15 mm | 0.15 mm |
  | Analog | 0.15 mm | 0.15 mm | 0.15 mm |
  | Power | 0.4 mm | 0.4 mm | 0.15 mm |
  | HighCurrent | 0.8 mm | 0.8 mm | 0.15 mm |

- The pair router drew camera and USB pairs as 0.15 mm tracks 0.4 mm apart, measured centre to centre.

| # | Layer | Role in the file | Copper fill (measured) | Reference for signals next to it |
|---|---|---|---|---|
| 1 | F.Cu (top) | signal | parts, plus local pours: VMOT, GND, +24V, heater, input | In1 GND |
| 2 | In1.Cu | plane | **GND, solid** (69,126 mm² of 74,360 mm² board area) | - |
| 3 | In2.Cu | signal | none | In1 GND (good) |
| 4 | In3.Cu | signal | none | In4 split power (weak: see below) |
| 5 | In4.Cu | plane | **split power**: +3V3, VMOT, +24V | - |
| 6 | In5.Cu | signal | none | In6 GND (good) |
| 7 | In6.Cu | plane | **GND, solid** (69,126 mm²) | - |
| 8 | B.Cu (bottom) | signal | local pours: VMOT, input and heater nets | In6 GND |

## Not in the board file

The board has **no stackup table**. The file does not set:
- dielectric thicknesses (core and prepreg);
- dielectric constant (Er) or loss;
- copper weights per layer;
- soldermask thickness.

KiCad would use its defaults, and those are not a fabricator's real build.

**Pair impedance therefore cannot be calculated from this board yet.** That is why impedance is listed as "not set" everywhere in the project.

## What the layout engineer needs to do

1. **Pick the fabricator's real stackup.** Choose an 8-layer, 1.6 mm, impedance-controlled build, for example one of JLCPCB's listed 8-layer stackups. Enter it in KiCad under Board Setup → Physical Stackup.
   - Keep the layer roles above.
   - Copper: 1 oz outer was assumed in all current calculations. Inner copper weight is open.
2. **Calculate pair widths and gaps** with the fabricator's impedance calculator for:
   - USB: 90 Ω differential
   - HDMI, MIPI camera (CSI) and display (DSI): 100 Ω differential
   - CAN: about 120 Ω differential (not critical at this length)

   The current 0.15 / 0.25 mm gap pairs were not designed to any impedance.
3. **Route fast pairs on F.Cu, In2, In5 or B.Cu**, each next to a solid GND plane.
   - Do not use In3: its neighbour In4 is a split power plane, and pairs crossing a split lose their return path.
4. **Put the impedance requirement on the fabrication drawing**, so the fabricator controls it.

Calculated or recommended only: items 1 to 4 above. Measured: layer roles, fills, thickness, widths.
