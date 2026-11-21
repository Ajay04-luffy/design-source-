"""Build docs/Schematic-Validation-Manual.pdf:  python3 -I docs/manual/build_manual.py [--no-pdf]
Joins content.py (hand-written explanations) with the generated part list, netlist and KiCad sheet drawings.
Fails if any part on any sheet is not explained by a row in content.py."""
import sys, os, re, json, html, glob, shutil, subprocess, collections, urllib.parse
from fnmatch import fnmatchcase as fm
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(f"{HERE}/../..")
sys.path[:0] = [HERE, f"{ROOT}/hw/gen"]
import content as CT
from pinmap import PINS

E = html.escape
parts = json.load(open(f"{ROOT}/hw/mainboard/partlist.json"))
nets = json.load(open(f"{ROOT}/hw/mainboard/netlist.json"))
pj = json.load(open(f"{ROOT}/hw/gen/parts.json"))
MFR = {v.get("code"): v.get("mfr", "") for v in pj.values()}
PINFN = {(r, p): f for r, p, f in re.findall(r'\(node\s*\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)\s*\(pinfunction "([^"]*)"\)', open(f"{ROOT}/hw/mainboard/mainboard.net").read())}
by_sheet = collections.defaultdict(list)
for p in parts: by_sheet[p["sheet"]].append(p)
prefix = lambda ref: re.match(r"[A-Z]+", ref).group()
nat = lambda ref: (prefix(ref), int(re.sub(r"\D", "", ref) or 0))
TWO = {"R", "C", "D", "L", "F", "FB"}

def norm(sheet, n): return re.sub(r"^M\d+_", "M_", n) if sheet.startswith("drv") and sheet != "drvpwr" else n
def show(n): return re.sub(r"^M_", "Mn_", n)

def matches(p, sel):
    pre, ng, vg = (sel.split("|", 2) + [None])[:3]
    if prefix(p["ref"]) != pre or (vg and not fm(p["value"], vg)): return False
    pn = [norm(p["sheet"], n) for n in p["pins"].values() if n]; gl = ng.split()
    if not all(any(fm(n, g) for n in pn) for g in gl): return False
    return not (pre in TWO and len(p["pins"]) == 2) or all(any(fm(n, g) for g in gl) for n in pn)

def assign(ch, sheet):
    """row index (block, row) -> parts; raises on unexplained parts."""
    out = collections.defaultdict(list); left = []
    for p in by_sheet[sheet]:
        for bi, (_, rows) in enumerate(ch["blocks"]):
            hit = next((ri for ri, r in enumerate(rows) if matches(p, r[0])), None)
            if hit is not None: out[(bi, hit)].append(p); break
        else: left.append(p)
    return out, left

missing = []
for ch in CT.CHAPTERS:
    ch["assign"] = {}
    for s in ch["sheets"]:
        ch["assign"][s], left = assign(ch, s)
        missing += [(s, p["ref"], p["value"], p["pins"]) for p in left]
if missing:
    for m in missing[:60]: print("UNEXPLAINED", m)
    sys.exit(f"{len(missing)} parts have no explanation row in content.py")
assert sum(len(v) for ch in CT.CHAPTERS for a in ch["assign"].values() for v in a.values()) == len(parts)

# ---- drawings ---------------------------------------------------------------------------------------------------------------
SVG = {"top": "mainboard.svg", "power": "Power input", "mcu": "MCU core", "drvpwr": "Driver gate supply", "drv": "Stepper driver M1 ", "safety": "Safety chain",
       "fans": "Fans (", "inputs": "Endstops", "temps": "Temperature inputs", "misc": "microSD", "can": "CAN-FD", "usb": "USB-C", "cm5": "Compute Module"}
def svg(key):
    src = [f for f in glob.glob(f"{HERE}/svg/mainboard*.svg") if SVG[key] in os.path.basename(f)]
    assert len(src) == 1, (key, src)
    t = open(src[0]).read(); return t[t.index("<svg"):]      # inline, so the script at the end of the page can crop it to its content

# ---- small helpers -----------------------------------------------------------------------------------------------------------
def table(head, rows, cls=""):
    h = "".join(f"<th>{c}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'

def pkg(fp):
    f = fp.split(":")[-1]; m = re.search(r"_(\d{4})_\d{4}Metric", f)
    return m.group(1) if m else f.replace("_", " ")[:34]

def between(ps):
    seen = []
    for p in ps:
        t = " to ".join(show(norm(p["sheet"], n)) if n else "not connected" for n in p["pins"].values())
        if t not in seen: seen.append(t)
    return "; ".join(E(t) for t in seen[:4]) + (f"; ... ({len(seen)} in all, same pattern)" if len(seen) > 4 else "")

def values(ps):
    c = collections.Counter((p["value"], pkg(p["fp"])) for p in ps)
    return "<br>".join(f"{E(v)} <span class=g>[{E(k)}]</span>" for (v, k) in c)

def feature(p):
    for g, t in CT.FEATURES:
        if fm(p["value"], g): return t
    for g, t in CT.CONNECTOR_FEATURES:
        if fm(p["fp"], g): return t
    kind = {"R": "Chip resistor", "C": "Ceramic chip capacitor"}.get(prefix(p["ref"]), "Part")
    return f"{kind} {p['value']}, size {pkg(p['fp'])}."

def pin_key(k): return (0, int(k)) if k.isdigit() else (1, k)
def card(p, only_connected=False, skip_gnd=False, eg=False):
    rows = []
    for k in sorted(p["pins"], key=pin_key):
        n = p["pins"][k]; fn = PINFN.get((p["ref"], k), "")
        if (only_connected and not n) or (skip_gnd and n == "GND"): continue
        fn = re.sub(r"~\{([^}]*)\}", r"/\1", re.sub(rf"_{re.escape(k)}$", "", fn))      # netlist names carry a _<pin> suffix; ~{X} = active low
        if fn.startswith("Pin_") or fn == k: fn = ""
        rows.append((E(k), E(fn), E(n) if n else "<span class=g>not connected</span>"))
    note = ""
    if only_connected or skip_gnd:
        note = f"<div class=g>{sum(1 for n in p['pins'].values() if not n)} pins not connected, {sum(1 for n in p['pins'].values() if n == 'GND')} pins on GND{' (not listed)' if skip_gnd else ''}.</div>"
    big = " big" if len(rows) > 30 else ""
    return (f'<div class="card{big}"><div class=ct>{"e.g. " if eg else ""}{E(p["ref"])} &mdash; {E(p["value"])} <span class=g>[{E(pkg(p["fp"]))}]</span></div>'
            + table(["Pin", "Name", "Net"], rows, "pin") + note + "</div>")

KIND = {"CALC": "Re-calculate", "DS": "Compare with datasheet", "MEAS": "Measure on prototype", "RULE": "Reviewer to decide"}
TAG = {"power": "PWR", "mcu": "MCU", "drvpwr": "GSP", "drv": "DRV", "safety": "SAF", "fans": "FAN", "inputs": "INP", "temps": "TMP", "misc": "MSC", "can": "CAN", "usb": "USB", "cm5": "CM5"}

# ---- chapters ---------------------------------------------------------------------------------------------------------------
def chapter_html(no, ch):
    s0 = ch["sheets"][0]; a = ch["assign"][s0]; o = []
    o.append(f'<section class=sch><h2>{no}. {E(ch["title"])} &mdash; schematic drawing</h2>{svg(ch["key"])}</section>')
    o.append(f'<h2 class=pb>{no}. {E(ch["title"])}</h2><h3>{no}.1 What this circuit does</h3><p>{E(ch["purpose"])}</p>')
    o.append(f"<h3>{no}.2 Every part: where it is connected and why</h3><p class=g>{len(by_sheet[s0])} parts on this sheet. Part numbers in the first column match the drawing and the board.</p>")
    for bi, (bt, rows) in enumerate(ch["blocks"]):
        tr = []
        for ri, (sel, where, why) in enumerate(rows):
            ps = sorted(a.get((bi, ri), []), key=lambda p: nat(p["ref"]))
            if ps: tr.append((", ".join(p["ref"] for p in ps), values(ps), E(where) if where else between(ps), E(why)))
        if tr: o.append(f"<h4>{E(bt)}</h4>" + table(["Parts", "Value [package]", "Connected between", "What it does and why it is connected this way"], tr, "conn"))
    o.append(f"<h3>{no}.3 Pin-out of every IC and connector</h3><div class=pins>")
    seen = set()
    for p in sorted(by_sheet[s0], key=lambda p: nat(p["ref"])):
        pre = prefix(p["ref"])
        if pre in ("U", "J", "JP"):
            mcu, cm5 = p["value"].startswith("STM32"), p["value"].startswith("CM5 pins")
            o.append(card(p, only_connected=mcu or cm5, skip_gnd=cm5))
        elif pre in ("Q", "Y", "BZ", "SW") or (pre == "D" and len(p["pins"]) > 2):
            if p["value"] not in seen: seen.add(p["value"]); o.append(card(p, eg=True))
    o.append("</div><p class=g>Two-pin parts (resistors, capacitors, diodes, fuses) are covered by the connection tables above. For diodes pin 1 is the cathode, pin 2 the anode.</p>")
    o.append(f"<h3>{no}.4 What to validate</h3>" + table(["No.", "Type", "Check", "Result / initials"],
             [(f"{TAG[ch['key']]}-{i:02d}", KIND[k], E(t), "") for i, (k, t) in enumerate(ch["checks"], 1)], "chk"))
    return "".join(o)

# ---- front matter -----------------------------------------------------------------------------------------------------------
def block_diagram():
    W, H = 1000, 590; o = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="Helvetica,Arial" font-size="12">']
    def box(x, y, w, h, title, sub="", fill="#eef3fa"):
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="{fill}" stroke="#345" stroke-width="1"/>')
        o.append(f'<text x="{x + w / 2}" y="{y + 17}" text-anchor="middle" font-weight="bold">{E(title)}</text>')
        for i, l in enumerate(sub.split("|") if sub else []): o.append(f'<text x="{x + w / 2}" y="{y + 33 + i * 14}" text-anchor="middle" font-size="10.5" fill="#333">{E(l)}</text>')
    def link(x1, y1, x2, y2, label=""):
        o.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#345" stroke-width="1.2"/>')
        if label: o.append(f'<text x="{(x1 + x2) / 2}" y="{(y1 + y2) / 2 - 4}" text-anchor="middle" font-size="9.5" fill="#024">{E(label)}</text>')
    box(20, 20, 200, 78, "Compute Module 5 (optional)", "Klipper host, web interface|HDMI, camera, display", "#f6efe2")
    box(20, 150, 200, 64, "USB hub (4 port)", "port 1 MCU, ports 2-3 USB-A")
    box(20, 262, 200, 64, "2 USB multiplexers", "route USB-C to CM5 or MCU")
    box(20, 372, 200, 50, "USB-C socket", "device port")
    box(20, 470, 200, 100, "Power", "VIN 24 V and VMOT 24-48 V:|fuse, ideal diode, hot-swap|+12V, +5V, +5V_CM5, +3V3|brake clamp, +12V_GATE", "#e9f5e6")
    box(340, 20, 150, 550, "MCU STM32H743", "real-time control|Klipper or Marlin||SPI1, SPI2, ADC3,|6 timers, FDCAN1,|SDMMC1, USB, 3 UARTs,|I2C1||138 of 140 I/O used", "#fdf3d8")
    R = [("10 stepper drivers TMC5160A", "8 MOSFETs each -> 10 motors", "SPI1 + STEP DIR EN CS DIAG x10"),
         ("Safety chain", "stop loop, heater bus switch,|2 heaters, 2 SSR outputs", "SAFE_EN, HE0, HE1, BED, CHAMBER"),
         ("Fans", "6 PWM + tach, 1 always on", "6 PWM, 6 tach"),
         ("Temperature inputs", "4 thermistor / PT1000 (ADC3)|2 thermocouple (SPI2)", "4 ADC, SPI2, 2 CS"),
         ("Digital inputs", "6 endstops, 8 filament,|BLTouch, probe", "17 inputs, 1 servo PWM"),
         ("CAN-FD toolhead port", "transceiver + switched 24 V", "FDCAN1"),
         ("Small peripherals", "microSD, RGB, beeper, accelerometer,|serial TFT, EEPROM, expansion", "SDMMC1, UART5, USART1, I2C1")]
    for i, (t, s, l) in enumerate(R):
        y = 20 + i * 80; box(740, y, 245, 66, t, s); link(490, y + 33, 740, y + 33, l)
    link(220, 45, 340, 45, "USART3 via 1 k"); link(220, 80, 340, 80, "reset + boot lines")
    link(120, 98, 120, 150, "USB host"); link(220, 182, 340, 182, "hub port 1 via mux"); link(120, 214, 120, 262); link(120, 326, 120, 372)
    link(220, 294, 340, 294, "USB PA11/PA12"); link(220, 520, 340, 520, "sense, faults")
    o.append("</svg>"); return "".join(o)

POWER_TREE = """<ul class=tree>
<li><b>VIN terminal (24 V)</b> &rarr; 15 A fuse &rarr; ideal diode &rarr; hot-swap (on 20.2 V, off 18.7 V / 30.2 V, 20 A) &rarr; <b>+24V</b><ul>
 <li>TPS54560 &rarr; <b>+12V</b> (5 A): fans through 3 A fuse (+12V_FAN), heater and SSR gate drivers</li>
 <li>TPS54560 &rarr; <b>+5V</b> (5 A): sensors (+5V_IO), RGB (+5V_RGB), TFT (+5V_TFT), USB-A ports, CAN transceiver, beeper, HDMI 5 V<ul>
   <li>diode OR with USB-C VBUS &rarr; TPS62933 &rarr; <b>+3V3</b> (3 A): MCU, logic, driver logic supply, hub, SD card; ferrite &rarr; <b>VDDA</b> (ADC, thermistors)</li></ul></li>
 <li>TPS54560 &rarr; <b>+5V_CM5</b> (5 A): compute module only; the module makes <b>CM5_3V3</b> for camera, display and its LEDs</li>
 <li>LM74502 switch (on while SAFE_OK) &rarr; <b>+24V_HTR</b>: 2 heater outputs (8 A fuse each), 2 SSR outputs (100 mA fuse each)</li>
 <li>LM74502 switch (on while stop loop closed) &rarr; 5 A fuse &rarr; <b>+24V_CAN</b>: toolhead</li>
 <li>200 mA fuse &rarr; <b>+24V_IO</b>: inductive probe supply; 4.7 k &rarr; emergency-stop loop</li></ul></li>
<li><b>VMOT terminal (24-48 V)</b> &rarr; 15 A fuse &rarr; ideal diode &rarr; hot-swap (on 19.2 V, off 17.8 V / 52.5 V, 20 A) &rarr; <b>VMOT</b><ul>
 <li>10 motor bridges (each with 100 uF + 2 x 4.7 uF)</li>
 <li>brake clamp: dumps into 10 ohm above 53.6 V, self-powered</li>
 <li>TPS54560 &rarr; <b>+12V_GATE</b>: gate and analog supply of the 10 drivers (1 ohm each)</li></ul></li></ul>"""

STATES = [("No supply, USB-C only", "+3V3 is made from USB. MCU can be flashed. +5V and +24V stay off (diodes block back-feed). Heaters, fans and motors have no power."),
          ("24 V only, VMOT off", "All logic, heaters, fans, toolhead work. Drivers have logic supply but no motor supply; motors cannot move."),
          ("VMOT only, 24 V off", "Bridges and +12V_GATE are powered, +3V3 is off. Drivers must hold themselves off by their own under-voltage reset (check DRV-09)."),
          ("MCU in reset or firmware not started", "All MCU pins float. Pull-downs hold SAFE_EN, heater, SSR, fan and beeper signals low; pull-ups hold driver enables and chip selects high. Result: heater bus off, drivers off, fans off."),
          ("Stop loop open", "SAFE_OK low: heater bus off, gate drivers disabled, all stepper drivers disabled, toolhead 24 V off. Firmware is told through ESTOP_SENSE."),
          ("Firmware hang", "Covered by the MCU's internal watchdog (enabled by Klipper and Marlin): the MCU resets and the reset state above applies."),
          ("Supply outside limits", "Hot-swap controllers switch the rail off (VIN below 18.7 V or above 30.2 V; VMOT below 17.8 V or above 52.5 V) and set a fault flag."),
          ("Motor regeneration", "VMOT above 53.6 V: brake clamp dumps energy into resistors; MCU sees BRAKE_ACTIVE.")]

def front():
    o = ['<div class=cover><h1>3D-printer mainboard, revision A</h1><div class=sub>Schematic validation manual</div>',
         f'<p>10 stepper drivers (TMC5160A) &middot; STM32H743 &middot; Compute Module 5 socket &middot; 24 V logic + 24-48 V motor supply</p>',
         f'<p>Issued 13 November 2026 &middot; schematic state: {len(parts) + 44} symbols ({len(parts)} placed parts), {len(nets)} nets, 22 sheets</p>',
         '<p class=warn><b>Status of this design.</b> The schematic was produced with an AI design assistant from datasheets. It has not been reviewed by a qualified electronics engineer and no board has been built or measured. This manual exists so that such a review can be done. Nothing is to be treated as verified unless section 1.2 lists it as checked by a tool.</p></div>']
    o.append("<h2 class=pb>Contents</h2><ol class=toc><li>How to use this manual; what has and has not been checked</li><li>Overall design: block diagram, power tree, sheet list, operating states, top sheet</li><li>MCU pin assignment</li>")
    o += [f"<li>{E(c['title'])}</li>" for c in CT.CHAPTERS]
    o.append("</ol><p>Appendix A: component list with features. Appendix B: part numbers of driver channels 2-10. Appendix C: complete net list. Appendix D: sign-off sheet.</p>")
    o.append("""<h2 class=pb>1. How to use this manual</h2><h3>1.1 Method</h3>
<p>Work through chapters 4 to 15, one circuit at a time. Each chapter has the same four parts:</p>
<ol><li><b>Drawing</b> of the schematic sheet (A2 page: zoom in on screen, or print the companion file at full size). A name starting with / in a pin table means active low.</li>
<li><b>What the circuit does</b>, then a table of <b>every part</b> on the sheet: its number, value, the nets it sits between, what it does and why it is wired that way. Compare each row with the drawing.</li>
<li><b>Pin-out</b> of every IC and connector as it is wired. Compare each with the manufacturer's datasheet.</li>
<li><b>Checks</b>. Four kinds: <i>Re-calculate</i> (repeat the sum), <i>Compare with datasheet</i>, <i>Measure on prototype</i> (cannot be closed on paper), and <i>Reviewer to decide</i> (points where the author is unsure or sees a risk). Write the result in the last column.</li></ol>
<p>The complete KiCad drawing set (all 22 sheets, including driver channels 2-10) is in the companion file <b>Schematic-all-sheets.pdf</b>. Appendix C lists every net with every pin on it.</p>
<h3>1.2 Checked by tools on this exact schematic state</h3>""")
    o.append(table(["Check", "Result", "What it proves and what it does not"], [
        ("KiCad electrical rules check", "0 errors, 4 cosmetic warnings", "No output-to-output conflicts, no unconnected pins that should be connected, every power net is driven. Does not prove the circuit is right."),
        ("Netlist comparison (intended connections vs. KiCad's exported netlist)", "0 differences", "The drawing contains exactly the connections the design source asks for."),
        ("Symbol pin vs. footprint pad", "0 errors", "Every schematic pin number exists as a pad on its footprint. Does not prove the pin numbers match the real part: that is the datasheet comparison in each chapter."),
        ("MCU alternate-function check", "all signals valid, 138 of 140 I/O used", "Each peripheral signal is on a pin that offers it, according to ST's pin data file."),
        ("Every part explained", f"{len(parts)} of {len(parts)}", "This manual's build fails if any part is not covered by a row in a connection table.")], "wide"))
    o.append("""<h3>1.3 Not checked</h3><ul><li>No independent human review yet (this document starts it).</li><li>No circuit simulation.</li>
<li>No prototype: every 'Measure on prototype' item is open.</li><li>Component values come from datasheet equations and typical circuits; tolerances were only partly analysed.</li>
<li>Stock, price and second sources of about 60 recently added parts were not re-checked (new part numbers: TPS2493PWR, IPB033N10N5LF).</li>
<li>EMC: no input filters, no motor-cable filters; nothing measured.</li>
<li>The PCB layout is in progress and is not part of this validation. It is an 8-layer board, 316 x 204 mm, auto-routed and not finished.</li></ul>
<h3>1.4 Design rules applied everywhere</h3><ul>
<li>Every MCU output that switches power has a resistor that holds it in the safe state while the MCU pin floats.</li>
<li>Every signal that leaves the board passes a series resistor and a clamp, or a dedicated protection part.</li>
<li>Every supply that leaves the board has its own fuse.</li><li>Every rail and every power output has an indicator LED.</li>
<li>Reference designators in this manual are the ones on the drawing and on the board.</li></ul>""")
    o.append('<h2 class=pb>2. Overall design</h2><h3>2.1 Block diagram</h3>' + block_diagram() + "<h3>2.2 Power tree</h3>" + POWER_TREE)
    o.append("<h3>2.3 Sheets</h3>" + table(["Chapter", "Sheet(s)", "Content", "Parts"],
             [(i, E(", ".join(c["sheets"]) if len(c["sheets"]) < 3 else f"{c['sheets'][0]} ... {c['sheets'][-1]}"), E(c["title"]), sum(len(by_sheet[s]) for s in c["sheets"])) for i, c in enumerate(CT.CHAPTERS, 4)], "wide"))
    o.append("<h3>2.4 Operating and fault states</h3>" + table(["State", "What the hardware does"], [(E(a), E(b)) for a, b in STATES], "wide"))
    o.append(f'<section class=sch><h2>2.5 Top sheet (sheet hierarchy)</h2>{svg("top")}</section>')
    # MCU pin table
    where = collections.defaultdict(set)
    for p in parts:
        for n in p["pins"].values():
            if n and p["sheet"] != "mcu": where[n].add(re.sub(r"drv\d+", "drv", p["sheet"]))
    def pk(item): m = re.match(r"P([A-K])(\d+)", item[1][0]); return (m.group(1), int(m.group(2)))
    rows = [(E(pin), E(net), E(fn or "GPIO"), E(", ".join(sorted(where[net])) or "mcu")) for net, (pin, fn) in sorted(PINS.items(), key=pk)]
    o.append('<h2 class=pb>3. MCU pin assignment</h2><p>One row per used MCU pin. "Function" is the peripheral signal the firmware must select; GPIO means plain input or output. "Used on" names the sheet where the signal goes.</p><div class=cols2>'
             + table(["Pin", "Net", "Function", "Used on"], rows, "pin") + "</div>")
    return "".join(o)

def appendices():
    o = ['<h2 class=pb>Appendix A. Component list with features</h2><p>One row per part type. Quantity is per board.</p>']
    g = collections.OrderedDict()
    for p in sorted(parts, key=lambda p: nat(p["ref"])): g.setdefault((p["value"], p["fp"], p["lcsc"]), []).append(p)
    rows = []
    for (v, fp, lc), ps in g.items():
        if prefix(ps[0]["ref"]) == "TP": continue
        refs = [p["ref"] for p in ps]; r = ", ".join(refs[:6]) + (f" ... ({len(refs)})" if len(refs) > 6 else "")
        rows.append((len(ps), E(r), E(v), E(pkg(fp)), E(ps[0]["mpn"] or v), E(MFR.get(lc, "")), E(lc or ""), E(feature(ps[0]))))
    o.append(table(["Qty", "Parts", "Value", "Package", "Manufacturer part no.", "Maker", "LCSC no.", "Features"], rows, "cat"))
    # driver cross reference
    ch = next(c for c in CT.CHAPTERS if c["key"] == "drv"); rows = []
    for bi, (_, rr) in enumerate(ch["blocks"]):
        for ri, (sel, where, why) in enumerate(rr):
            cells = [", ".join(p["ref"] for p in sorted(ch["assign"][s].get((bi, ri), []), key=lambda p: nat(p["ref"]))) for s in ch["sheets"]]
            if any(cells): rows.append([E(why.split(":")[0].split(".")[0][:60])] + cells)
    o.append('<h2 class=pb>Appendix B. Part numbers of the ten driver channels</h2><p>Each row is one function from chapter 7; the columns give the part numbers on channels 1 to 10.</p>'
             + table(["Function"] + [f"M{i}" for i in range(1, 11)], rows, "xref"))
    rows = []
    for n in sorted(nets):
        nodes = nets[n]; rows.append((E(n), len(nodes), E(", ".join(nodes)) if len(nodes) <= 70 else "<span class=g>list omitted (supply net); every pin on it is shown in the pin-out tables</span>"))
    o.append('<h2 class=pb>Appendix C. Complete net list</h2><p>Every net with every part pin connected to it, written part.pin.</p>' + table(["Net", "Pins", "Connected pins"], rows, "netl"))
    rows = [(i, E(c["title"]), len(c["checks"]), *[sum(1 for k, _ in c["checks"] if k == kk) for kk in KIND], "", "") for i, c in enumerate(CT.CHAPTERS, 4)]
    tot = [sum(r[j] for r in rows) for j in range(2, 7)]
    rows.append(("", "<b>Total</b>", *tot, "", ""))
    o.append('<h2 class=pb>Appendix D. Sign-off sheet</h2>' + table(["Ch.", "Circuit", "Checks", "Calc.", "Datasheet", "Measure", "Decide", "Open items left", "Passed (initials, date)"], rows, "wide")
             + "<p style='margin-top:14mm'>Reviewer name: ______________________________ &nbsp; Qualification: ______________________________</p>"
               "<p style='margin-top:8mm'>Overall result: &nbsp; &#9744; schematic accepted &nbsp; &#9744; accepted with listed changes &nbsp; &#9744; not accepted</p>"
               "<p style='margin-top:8mm'>Signature: ______________________________ &nbsp; Date: ______________</p>")
    return "".join(o)

CSS = """
@page { size: A4; margin: 14mm 12mm 15mm 12mm; @bottom-center { content: "Mainboard rev A - schematic validation manual - page " counter(page); font: 7.5pt Helvetica, Arial; color: #666 } }
@page sch { size: 594mm 420mm; margin: 8mm; }
body { font: 9.2pt/1.35 Helvetica, Arial, sans-serif; color: #111; }
h1 { font-size: 26pt; margin: 0 } h2 { font-size: 14pt; border-bottom: 1.2pt solid #345; padding-bottom: 2pt; margin: 0 0 6pt }
h3 { font-size: 11pt; margin: 12pt 0 4pt; break-after: avoid } h4 { font-size: 9.5pt; margin: 9pt 0 3pt; color: #234; break-after: avoid }
.pb { break-before: page } .g { color: #666; font-size: 0.92em }
.cover { margin-top: 60mm } .cover .sub { font-size: 18pt; color: #345; margin: 4mm 0 14mm } .warn { border: 1pt solid #a40; background: #fff4ec; padding: 6pt; margin-top: 20mm }
.sch { page: sch; break-before: page; break-after: page } .sch svg { width: 100%; height: 385mm }
table { border-collapse: collapse; width: 100%; font-size: 7.4pt; line-height: 1.25 } thead { display: table-header-group } tr { break-inside: avoid }
th { background: #dde5ee; text-align: left } th, td { border: 0.3pt solid #999; padding: 1.5pt 3pt; vertical-align: top; overflow-wrap: break-word }
table.conn td:nth-child(1) { width: 15% } table.conn td:nth-child(2) { width: 15% } table.conn td:nth-child(3) { width: 24% }
table.chk td:nth-child(1) { width: 8%; white-space: nowrap } table.chk td:nth-child(2) { width: 13% } table.chk td:nth-child(4) { width: 14% }
table.wide { font-size: 8pt } table.cat { font-size: 6.6pt } table.cat td:nth-child(8) { width: 30% } table.cat td:nth-child(2) { width: 12% } table.xref, table.netl { font-size: 6pt } table.netl td:nth-child(1) { width: 14% }
.pins { column-count: 3; column-gap: 4mm } .card { break-inside: avoid; margin: 0 0 3mm } .card.big { break-inside: auto } .ct { font-weight: bold; font-size: 7.6pt; background: #eef3fa; padding: 1.5pt 3pt; border: 0.3pt solid #999; border-bottom: 0 }
table.pin { font-size: 6.6pt } table.pin td:nth-child(1) { width: 14% } .cols2 { column-count: 2; column-gap: 5mm }
ul.tree, ul.tree ul { list-style: none; padding-left: 5mm; border-left: 0.8pt solid #9ab; margin: 2pt 0 } ul.tree li { margin: 3pt 0 } ol.toc li { margin: 2pt 0 }
svg { width: 100%; height: auto }
"""

doc = ("<!doctype html><html><head><meta charset=utf-8><title>Mainboard rev A - schematic validation manual</title><style>" + CSS + "</style></head><body>"
       + front() + "".join(chapter_html(i, c) for i, c in enumerate(CT.CHAPTERS, 4)) + appendices() + """<script>for (const s of document.querySelectorAll('section.sch > svg')) { const b = s.getBBox(), m = 4;
s.setAttribute('viewBox', `${b.x - m} ${b.y - m} ${b.width + 2 * m} ${b.height + 2 * m}`); s.removeAttribute('width'); s.removeAttribute('height'); }</script></body></html>""")
open(f"{HERE}/manual.html", "w").write(doc)
print("parts explained:", len(parts), " chapters:", len(CT.CHAPTERS), " checks:", sum(len(c["checks"]) for c in CT.CHAPTERS), " html bytes:", len(doc))

if "--no-pdf" not in sys.argv:
    out = f"{ROOT}/docs/Schematic-Validation-Manual.pdf"; prof = sys.argv[sys.argv.index("--profile") + 1] if "--profile" in sys.argv else f"{HERE}/.chrome"
    r = subprocess.run(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--generate-pdf-document-outline", f"--user-data-dir={prof}", f"--print-to-pdf={out}",
                        "file://" + urllib.parse.quote(f"{HERE}/manual.html")], capture_output=True, text=True, timeout=900)
    print(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "", os.path.getsize(out) if os.path.exists(out) else "NO PDF")
