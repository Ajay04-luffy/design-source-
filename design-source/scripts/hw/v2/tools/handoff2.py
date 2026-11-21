"""Write docs/Layout-Handoff-v2.md from the saved board and the outputs of the test sequence. KiCad Python, from hw/v2:
    handoff2.py board.kicad_pcb drc.json checks.txt out.md
checks.txt = the text output of tools/check_all.sh + parity.py on the same board (pasted into section 1)."""
import sys, re, json, collections, pcbnew
brd, drc, chk, out = sys.argv[1:5]; b = pcbnew.LoadBoard(brd); MM = pcbnew.ToMM; d = json.load(open(drc))
b.BuildConnectivity(); c = b.GetConnectivity()
PAIR = re.compile(r"^(CAM_D\d|DSI_D\d|DSI_C|HDMI_D\d|HDMI_CK|CAM_C)[PN]$|^(CM5_OTG|CM5_USB|HUB1|USBA\d|USBC|USBX|USB_MCU)_D[PM]$|^CAN[HL]$")
HC = re.compile(r"^M\d+_O[AB][12]$|^M\d+_RS[AB]$|^(VIN|VMOT)_|^HE\d_[PN]$|^\+24V_|^B\w+_SW$|^BRK_|^\+12V_FAN$|^FAN\d_N$|^\+5V_CM5$")
PLANE = {"GND", "+3V3", "VMOT", "+24V"}
bb = b.GetBoardEdgesBoundingBox()
# open connections from the ratsnest (no 499 cap)
rows = []
for code, ni in b.GetNetsByNetcode().items():
    n = ni.GetNetname()
    if not n: continue
    items = [p for p in b.GetPads() if p.GetNetCode() == code]
    groups = []; seen = set()
    for p in items:
        k = (p.GetParentFootprint().GetReference(), p.GetNumber())
        if k in seen: continue
        g = {(q.GetParentFootprint().GetReference(), q.GetNumber()) for q in c.GetConnectedItems(p) if q.Type() == pcbnew.PCB_PAD_T} | {k}
        seen |= g; groups.append((p, g))
    if len(groups) > 1 and not (n in PLANE):
        for p, g in groups[1:]:
            kind = "high-current" if HC.search(n) else "fast pair" if PAIR.search(n) else "signal"
            rows.append((kind, n, f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()} @ {MM(p.GetPosition().x):.1f}, {MM(p.GetPosition().y):.1f}"))
errs = [v for v in d["violations"] if v["severity"] == "error"]
narrow = min(((MM(t.GetWidth()), t.GetNetname(), MM(t.GetStart().x), MM(t.GetStart().y)) for t in b.GetTracks() if t.Type() != pcbnew.PCB_VIA_T), default=None)
o = ["# Layout handoff - printer mainboard, second layout (hw/v2)\n",
     f"Board file: `hw/v2/mainboard.kicad_pcb` (KiCad 10), {MM(bb.GetWidth()):.1f} x {MM(bb.GetHeight()):.1f} mm, 8 copper layers:",
     "F.Cu signal / In1 GND / In2 signal / In3 signal / In4 power split (+3V3, +24V, VMOT) / In5 signal / In6 GND / B.Cu signal.\n",
     "## 1. Measured state of the saved file (one test run)\n", "```", open(chk).read().strip(), "```\n",
     f"Rule-check errors: {len(errs)} ({', '.join(sorted({e['type'] for e in errs})) or 'none'}). Narrowest track: "
     + (f"{narrow[0]:.3f} mm ({narrow[1]} at {narrow[2]:.1f}, {narrow[3]:.1f})" if narrow else "-") + ".\n",
     "## 2. Known limits and items to check (not verified by a tool)\n",
     "- Bridge 4.7 uF ceramics sit beside the sense resistors, not at the drains: **calculated only, measure ringing on the prototype.**",
     "- Fast pairs: a pair router (`tools/pairs.py`) drew coupled pairs (0.15 mm tracks 0.4 mm apart, matched) for the camera lanes "
     "(CAM_D0, CAM_D3, CAM_C: one layer, 0 mismatch, about 90 % side by side) and short USB legs (ESD to jack). All other fast pairs "
     "(DSI, HDMI, USB hub, USB-C, OTG, mux) are two single 0.15 mm tracks from the local router: not coupled, not matched, impedance not set. "
     "Table `pairlen.py` in section 1 lists layers, lengths, mismatch and vias per pair. **Check function / eye on the prototype or re-route by hand.**",
     "- HDMI ESD U43/U44 sit next to the CM5 socket with one pad per line (flow-through pads not in the netlist): each HDMI line is a stub to the ESD. "
     "**Schematic item for the electronics engineer: give the TPD4E05U06 pass-through pads the same net as the opposite pad so pairs can run through.**",
     "- Calculated only (no tool measures it): copper current capacity (IPC-2221, 1 oz outer), bridge-ceramic ringing, pair impedance (not set).",
     "- Corner re-placed (Gate C2): USB hub U40 + crystal + passives on the back under the CM5 module, USB-A ESD next to each jack (back), "
     "USB-C CC resistors, VBUS capacitor and ESD next to J54 (back), HDMI aux ESD U45 next to J61 (back), camera J62 west of the module.",
     "- Beeper BZ1: the project library footprint has a line instead of a courtyard; corrected on this board only. **Fix the library footprint.**",
     "- Neck-downs to 0.112 / 0.187 mm exist only at TMC5160 pins on small-signal and VG nets.",
     "- Heater bus and input-chain fuse-to-FET areas run on F.Cu and B.Cu in parallel (F 4.57 + B 6.80 mm; F 4.34 + B 6.68 mm), 6 stitching vias per end.",
     "- Copper weight assumed 1 oz outer; current widths are IPC-2221 first estimates; no thermal simulation.",
     "- CM5 socket positions and the FPC contact side are from the drawings, not from official CAD.",
     "- Fan, thermistor 0-2 connectors and both heater outputs sit on the top edge; thermistor 3, the two thermocouple terminals and the endstop / "
     "filament / probe connectors sit inside the board (no free edge length).\n",
     f"## 3. Open connections ({len(rows)})\n", "| Kind | Net | Unjoined pad |"]
WHY = {"DSI_": "display pair, 100 mm from the inner socket rows to J63 below the bucks; one half routed by the single-track router walls in the other",
       "CM5_USB_DP": "pair half: the single-track router took the other half; no room left beside it at the hub", "USBA1_DP": "pair half (same reason)",
       "USBA2_DP": "pair half (same reason)", "CAM_D2N": "pair half (same reason) at the camera connector", "CAM_SDA": "socket pin J57.82 has no free via spot (0.4 mm pitch, ground bars)",
       "CM5_3V3": "socket pins J57.78/84 1.2 mm apart, J57.80/82 between them, no via spot", "HDMI_HPD": "61 mm from the aux ESD at the jack to the socket, corridor full",
       "+5V": "D78 pin 2 boxed in by tracks around the HDMI 5 V fuse; next: a via beside D78 and an inner link to the +5V capacitor bar",
       "TH3": "102 mm analog line MCU to its filter capacitor C359, no corridor found", "BRK_12V": "R35 to Q7 15 mm through the crowded brake comparator area"}
why = lambda n: next((v for k, v in WHY.items() if n.startswith(k)), "")
o[-1] = "| Kind | Net | Unjoined pad | Reason |"; o.append("|---|---|---|---|")
o += [f"| {k} | {n} | {p} | {why(n)} |" for k, n, p in sorted(rows)]
o += ["\n## 4. How to repeat\n", "- Build: `hw/v2/tools/build_b.sh` (placement, board, power copper, fan-out, plane pins, checks).",
      "- Routing record and numbers: `hw/v2/LESSONS.md`, `.pcba-workflow/circuit-review.md`.",
      "- Checks: `hw/v2/tools/check_all.sh <board>`, `parity.py`, `hc_check.py`, `hc_layers.py`, `fp_check.py`."]
open(out, "w").write("\n".join(o) + "\n"); print("handoff:", len(rows), "open,", len(errs), "errors")
