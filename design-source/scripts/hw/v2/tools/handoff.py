"""Write docs/Layout-Handoff.md from the saved routed board and its full DRC report. Run with KiCad's Python from the project root:
    handoff.py hw/mainboard/mainboard_routed.kicad_pcb hw/out/handoff/drc-full.json hw/out/handoff/iso.json docs/Layout-Handoff.md"""
import sys, re, json, collections, pcbnew
brd, drc, iso, out = sys.argv[1:5]; b = pcbnew.LoadBoard(brd); MM = pcbnew.ToMM; d = json.load(open(drc))
HC = re.compile(r"^M\d+_O[AB][12]$|^M\d+_RS[AB]$|^(VIN|VMOT)_(RAW|F|P|S)$|^HE\d_[PN]$|^\+24V_(HTR|CAN|CAN_SW)$|^B\w+_SW$|^BRK_[RM]$|^\+12V_FAN$|^FAN\d_N$")
NEED = [(r"^M\d+_O", "motor output", 4.6, 2.0), (r"^M\d+_RS", "motor sense", 4.6, 2.0), (r"^(VIN|VMOT)_", "supply input chain", 15, 6.0), (r"^HE\d", "heater output", 8, 3.5),
        (r"^\+24V_HTR", "heater bus", 16, 6.0), (r"^\+24V_CAN", "toolhead supply", 5, 2.0), (r"SW$", "converter switch node", 5, 2.0), (r"^BRK", "brake", 5.4, 2.0), (r"FAN", "fans", 3, 1.2)]
PAIR = re.compile(r"^(USB|HUB|CM5_USB|CM5_OTG|HDMI_D|HDMI_CK|CAM_[DC]|DSI_[DC]|CANH|CANL)")
PLANE = {"GND", "+3V3", "VMOT", "+24V", "VDDA"}; STRIP = re.compile(r" *\[[^\]]*\]")
cut = {re.search(r"of (\S+) on", o["items"][0]["description"]).group(1) + "." + o["items"][0]["description"].split()[1] for o in json.load(open(iso))["unconnected_items"]}
bb = b.GetBoardEdgesBoundingBox(); rows = []; kinds = collections.Counter()
for u in d["unconnected_items"]:
    a, c = u["items"]; net = re.search(r"\[([^\]]*)\]", a["description"]).group(1)
    kind = "power / ground pin" if net in PLANE else "high-current" if HC.match(net) else "fast pair" if PAIR.match(net) else "signal"
    kinds[kind] += 1; f = lambda i: STRIP.sub("", i["description"])[:44] + f" @ {i['pos']['x']:.1f}, {i['pos']['y']:.1f}"
    rows.append((kind, net, f(a), f(c)))
wid = collections.defaultdict(lambda: [9.0, 0.0])
for t in b.GetTracks():
    if t.Type() != pcbnew.PCB_VIA_T and HC.match(t.GetNetname()): w = wid[t.GetNetname()]; w[0] = min(w[0], MM(t.GetWidth())); w[1] += MM(t.GetLength())
fam = collections.defaultdict(list)
for n, (w, L) in wid.items():
    for pat, name, amps, need in NEED:
        if re.search(pat, n): fam[(name, amps, need)].append((w, n)); break
errs = [v for v in d["violations"] if v["severity"] == "error"]
o = [f"# Layout handoff - printer mainboard rev A\n", f"Board file: `hw/mainboard/mainboard_routed.kicad_pcb` (KiCad 10). Size {MM(bb.GetWidth()):.1f} x {MM(bb.GetHeight()):.1f} mm, 8 copper layers.",
     "Stack: F.Cu signal / In1 GND / In2 signal / In3 signal / In4 power (VMOT, +24V, +3V3 split) / In5 signal / In6 GND / B.Cu signal.\n",
     "**This board must not be fabricated as it is.** It passes the rule check, but connections are missing and high-current paths are too narrow. Everything left to do is listed here.\n",
     "## 1. Measured state of the saved file\n", "| Check | Result |", "|---|---|",
     f"| Rule check (all severities) | {len(errs)} error ({', '.join(sorted({e['type'] for e in errs}))}: beeper BZ1 footprint outline), {len(d['violations']) - len(errs)} warnings (back-side text not mirrored 199, dangling track/via ends 55) |",
     f"| Open connections (KiCad connectivity) | **{len(d['unconnected_items'])}**: " + ", ".join(f"{k} {v}" for k, v in kinds.most_common()) + " |",
     f"| Power groups with no path to their plane | **{len(cut)}**: {', '.join(sorted(cut))} |",
     "| Schematic vs board | parity check reported 0 differences, but the routed board has no schematic under its own project name, so treat this as not proven; re-run from the main project |",
     "| Schematic electrical rule check | 0 errors, 4 cosmetic warnings; 802 nets intended = 802 in KiCad |\n",
     "## 2. Work list, in order\n",
     "1. **Cut-off power groups (section 3).** Each is a chip pin boxed in on all layers. Fix by moving one neighbouring fan-out via or inner track by 0.3-1 mm, then a short stub to a plane via. For driver pin 19 (GND) tie straight to the exposed pad after moving the DIR via beside it.",
     "2. **High-current paths (section 4).** Replace narrow track sections by copper areas or wider tracks; several vias at every layer change and at every plane tie of bridge supply pads, converter input pins and driver supply pins.",
     "3. **Remaining open signals (section 5).**",
     "4. **Fast pairs**: USB (90 ohm), HDMI and MIPI camera/display (100 ohm), CAN. They were laid by an autorouter without impedance or length control; some pieces were removed to free power pins. Re-route by hand over an unbroken ground plane (In1 or In6), not over the split plane In4.",
     "5. **No 3.3 V plane under the stepper-driver band** (In4 is VMOT there). The driver logic-supply pins hang on routed tracks. Add a 3.3 V trunk or a plane island.",
     "6. Converter loops, decoupling distances and analog tracks were not reviewed after autorouting. Check each against the datasheet layout section.",
     "7. Clean up: dangling track and via ends, back-side text mirroring, BZ1 courtyard.",
     "8. CM5 connector positions and the 22-pin connector contact side: verify against the official CAD before fabrication.\n",
     "**Acceptance test**: rule check 0 errors; 0 open connections; `hw/pcb/iso.py` lists 0 cut-off groups; narrowest section of every net in section 4 at or above the needed width (or a thermal calculation that justifies less); pairs meet their impedance.\n",
     "## 3. Open connections on power and ground\n", "| Net | From | To |", "|---|---|---|"]
o += [f"| {n} | {a} | {c} |" for k, n, a, c in sorted(rows) if k == "power / ground pin"]
o += ["\n## 4. High-current paths: narrowest track section now\n", "Needed widths are first estimates for outer 1 oz copper and about 10 C rise; calculate per IPC-2152 for the final stack.\n",
      "| Path | Current (A) | Needed (mm) | Nets | Narrowest now (mm) | Worst nets |", "|---|---|---|---|---|---|"]
for (name, amps, need), l in sorted(fam.items()):
    l.sort(); o.append(f"| {name} | {amps} | {need} | {len(l)} | {l[0][0]:.2f} | {', '.join(n for w, n in l[:4])} |")
o += ["\nSome of these nets also have copper areas (zones named `hc ...`) in parallel; the table shows track sections only.\n",
      "## 5. Other open connections\n", "| Kind | Net | From | To |", "|---|---|---|---|"]
o += [f"| {k} | {n} | {a} | {c} |" for k, n, a, c in sorted(rows) if k != "power / ground pin"]
o += ["\n## 6. What was done by tools, and how to repeat the checks\n",
      "- Placement and board: `hw/pcb/place.py`, `hw/pcb/build_board.py`; rules and net classes: `hw/pcb/project.py`.",
      "- Routing: Freerouting 2.5.0 passes, then `hw/pcb/plane_stubs.py`, `hw/pcb/maze.py` (local grid router), `hw/pcb/seam.py` (two 1.6 mm strips inserted beside the MCU), `hw/pcb/hc_copper.py`, `hw/pcb/hc_widen.py`.",
      "- Tracks added by `maze.py` on power nets are short 0.15-0.4 mm necks to a single plane via. Treat every one as a place that needs more copper.",
      "- Rule check: `kicad-cli pcb drc --severity-all hw/mainboard/mainboard_routed.kicad_pcb`. Open count: `hw/pcb/opens.py`. Cut-off groups: `hw/pcb/iso.py`.",
      "- History of every attempt and its numbers: `.pcba-workflow/circuit-review.md` and `hw/pcb/route8/progress.txt`.",
      "- Not done: thermal analysis, signal-integrity analysis, EMC review, panel and assembly review, fabrication files."]
open(out, "w").write("\n".join(o) + "\n"); print("handoff written:", len(rows), "opens,", len(cut), "cut-off groups,", len(fam), "high-current families")
