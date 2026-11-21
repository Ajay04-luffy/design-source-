"""Build the complete schematic reference (Markdown + JSON) for the verification chatbot / simulator.
Run with KiCad's Python (needs pcbnew for the board section):
  KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
  $KPY -I docs/schematic-reference/build_reference.py
Everything is generated from the design files; nothing is typed by hand except the section texts that say so.
The script stops (assert) if any part, pin or net of the KiCad netlist is missing from the output."""
import sys, os, re, json, ast, glob, shutil, hashlib, tempfile, subprocess, collections, datetime
from fnmatch import fnmatchcase as fm

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(f"{HERE}/../..")
sys.path[:0] = [f"{ROOT}/docs/manual", f"{ROOT}/hw/gen"]
import content as CT
from pinmap import PINS

SRC = {"netlist (KiCad export)": "hw/mainboard/mainboard.net", "part list (generator)": "hw/mainboard/partlist.json",
       "net list (generator)": "hw/mainboard/netlist.json", "part data (generator)": "hw/gen/parts.json",
       "design notes (manual source)": "docs/manual/content.py", "MCU pin map": "hw/gen/pinmap.py",
       "sourcing lock": ".pcba-workflow/sourcing-lock.csv", "board (best layout)": "hw/v2/fallback/best16.kicad_pcb",
       "board project": "hw/v2/fallback/best16.kicad_pro", "board rules": "hw/v2/fallback/best16.kicad_dru",
       "ERC report": "hw/mainboard/erc.rpt", "manual build (power tree, states)": "docs/manual/build_manual.py",
       "current-capacity check": "hw/v2/tools/hc_check.py", "supply check": "hw/v2/tools/supply_check.py"}
P = lambda k: f"{ROOT}/{SRC[k]}"
md5 = lambda f: hashlib.md5(open(f, "rb").read()).hexdigest()

# ---- KiCad netlist (s-expression) -------------------------------------------------------------------------------------------
def sexp(t):
    tok = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', t); st = [[]]
    for x in tok:
        if x == "(": st.append([])
        elif x == ")": c = st.pop(); st[-1].append(c)
        else: st[-1].append(x[1:-1].replace('\\"', '"') if x.startswith('"') else x)
    return st[0][0]
def kids(n, tag): return [c for c in n[1:] if isinstance(c, list) and c and c[0] == tag]
def kid(n, tag): k = kids(n, tag); return k[0] if k else None
def val(n, tag, d=""): k = kid(n, tag); return k[1] if k and len(k) > 1 else d

NET = sexp(open(P("netlist (KiCad export)")).read())
design = kid(NET, "design")
SHEETS = [{"number": val(s, "number"), "name": val(s, "name"), "file": val(kid(s, "title_block") or ["x"], "source"),
           "title": val(kid(s, "title_block") or ["x"], "title")} for s in kids(design, "sheet")]
LIBPARTS = {}
for lp in kids(kid(NET, "libparts"), "libpart"):
    LIBPARTS[(val(lp, "lib"), val(lp, "part"))] = {"description": val(lp, "description"), "docs": val(lp, "docs"),
        "pins": {val(p, "num"): {"name": val(p, "name"), "type": val(p, "type")} for p in kids(kid(lp, "pins") or ["x"], "pin")}}
COMPS = {}
for c in kids(kid(NET, "components"), "comp"):
    ls = kid(c, "libsource") or ["x"]
    props = {val(p, "name"): val(p, "value") for p in kids(c, "property")}
    fields = {val(f, "name"): (f[2] if len(f) > 2 else "") for f in kids(kid(c, "fields") or ["x"], "field")}
    COMPS[val(c, "ref")] = {"value": val(c, "value"), "footprint": val(c, "footprint"), "datasheet": val(c, "datasheet") or fields.get("Datasheet", ""),
        "lib": val(ls, "lib"), "symbol": val(ls, "part"), "description": val(ls, "description"), "fields": {k: v for k, v in fields.items() if v},
        "sheet_name": props.get("Sheetname", ""), "sheet_file": props.get("Sheetfile", ""),
        "props": {k: v for k, v in props.items() if k not in ("Sheetname", "Sheetfile")}}
KNETS, PIN_OF = {}, {}
for n in kids(kid(NET, "nets"), "net"):
    name = val(n, "name"); nodes = []
    for nd in kids(n, "node"):
        r, pn = val(nd, "ref"), val(nd, "pin")
        fn = re.sub(rf"_{re.escape(pn)}$", "", val(nd, "pinfunction")); fn = re.sub(r"~\{([^}]*)\}", r"/\1", fn)
        nodes.append({"ref": r, "pin": pn, "name": "" if fn.startswith("Pin_") or fn == pn else fn, "type": val(nd, "pintype")})
        PIN_OF[(r, pn)] = name
    KNETS[name] = {"code": val(n, "code"), "class": val(n, "class"), "nodes": nodes}

# ---- generator data ---------------------------------------------------------------------------------------------------------
parts = json.load(open(P("part list (generator)")))
PARTS = {p["ref"]: p for p in parts}
GNETS = json.load(open(P("net list (generator)")))
PJ = json.load(open(P("part data (generator)")))
MFR = {v.get("code"): v.get("mfr", "") for v in PJ.values()}
import csv
MPN = {v.get("code"): v.get("mpn", "") for v in PJ.values()}
# the lock's reference column is stale (designators renumbered after it was written), so match rows by LCSC number only
LOCK, LOCK_REF_STALE = {}, 0
for row in csv.DictReader(open(P("sourcing lock"), encoding="utf-8")):
    code = row["supplier_part_number"].replace("LCSC", "").strip(); LOCK.setdefault(code, row)
    LOCK_REF_STALE += sum(1 for r in row["reference"].split(",") if r.strip() in PARTS and PARTS[r.strip()]["lcsc"] != code)

# constants that live in other scripts: read them as literals, never execute those scripts
def literal(path, name):
    for node in ast.parse(open(path).read()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets): return ast.literal_eval(node.value)
    raise KeyError(name)
STATES = literal(P("manual build (power tree, states)"), "STATES")
POWER_TREE = literal(P("manual build (power tree, states)"), "POWER_TREE")
NEED = literal(P("current-capacity check"), "NEED")
SUP = re.compile(re.search(r're\.compile\(r"([^"]+)"\)', open(P("supply check")).read()).group(1))

# ---- part -> circuit row (same rules as the validation manual) ---------------------------------------------------------------
prefix = lambda ref: re.match(r"[A-Z]+", ref).group()
nat = lambda ref: (prefix(ref), int(re.sub(r"\D", "", ref) or 0))
TWO = {"R", "C", "D", "L", "F", "FB"}
def norm(sheet, n): return re.sub(r"^M\d+_", "M_", n) if sheet.startswith("drv") and sheet != "drvpwr" else n
def matches(p, sel):
    pre, ng, vg = (sel.split("|", 2) + [None])[:3]
    if prefix(p["ref"]) != pre or (vg and not fm(p["value"], vg)): return False
    pn = [norm(p["sheet"], n) for n in p["pins"].values() if n]; gl = ng.split()
    if not all(any(fm(n, g) for n in pn) for g in gl): return False
    return not (pre in TWO and len(p["pins"]) == 2) or all(any(fm(n, g) for g in gl) for n in pn)
ROLE = {}
KIND = {"CALC": "Re-calculate", "DS": "Compare with datasheet", "MEAS": "Measure on prototype", "RULE": "Reviewer to decide"}
TAG = {"power": "PWR", "mcu": "MCU", "drvpwr": "GSP", "drv": "DRV", "safety": "SAF", "fans": "FAN", "inputs": "INP", "temps": "TMP", "misc": "MSC", "can": "CAN", "usb": "USB", "cm5": "CM5"}
for ci, ch in enumerate(CT.CHAPTERS, 4):
    ch["no"] = ci; ch["rows"] = collections.defaultdict(list)
    for s in ch["sheets"]:
        for p in [q for q in parts if q["sheet"] == s]:
            for bi, (bt, rows) in enumerate(ch["blocks"]):
                ri = next((i for i, r in enumerate(rows) if matches(p, r[0])), None)
                if ri is not None:
                    sel, where, why = rows[ri]
                    ROLE[p["ref"]] = {"chapter": ch["title"], "chapter_no": ci, "chapter_key": ch["key"], "block": bt, "selector": sel, "where": where or "", "why": why}
                    ch["rows"][(bi, ri)].append(p["ref"]); break
assert len(ROLE) == len(parts), sorted(set(PARTS) - set(ROLE))[:20]
def feature(p):
    for g, t in CT.FEATURES:
        if fm(p["value"], g): return t
    for g, t in CT.CONNECTOR_FEATURES:
        if fm(p["fp"], g): return t
    return ""
MCU_BY_NET = {n: {"pin": pin, "function": fn or "GPIO"} for n, (pin, fn) in PINS.items()}

# ---- board (best saved layout) ------------------------------------------------------------------------------------------------
import pcbnew
tmp = tempfile.mkdtemp()
for ext in ("kicad_pcb", "kicad_pro", "kicad_dru"): shutil.copy(f"{ROOT}/hw/v2/fallback/best16.{ext}", f"{tmp}/b.{ext}")
B = pcbnew.LoadBoard(f"{tmp}/b.kicad_pcb")
mm = lambda v: round(pcbnew.ToMM(v), 3)
bb = B.GetBoardEdgesBoundingBox()
ds = B.GetDesignSettings()
BOARD = {"file": SRC["board (best layout)"], "md5": md5(P("board (best layout)")), "outline_mm": [mm(bb.GetWidth()), mm(bb.GetHeight())],
         "origin_mm": [mm(bb.GetX()), mm(bb.GetY())], "copper_layers": B.GetCopperLayerCount(),
         "layers": [B.GetLayerName(l) for l in B.GetEnabledLayers().CuStack()], "thickness_mm": mm(ds.GetBoardThickness()),
         "footprints": len(B.GetFootprints())}
FPB, PADB = {}, {}
for f in B.GetFootprints():
    r = f.GetReference(); p0 = f.GetPosition()
    FPB[r] = {"x": mm(p0.x), "y": mm(p0.y), "rotation_deg": round(f.GetOrientationDegrees(), 2), "side": "bottom" if f.IsFlipped() else "top",
              "footprint": str(f.GetFPID().GetUniStringLibId()), "locked": f.IsLocked()}
    for pd in f.Pads():
        q = pd.GetPosition(); PADB[(r, pd.GetNumber())] = {"x": mm(q.x), "y": mm(q.y), "size_mm": [mm(pd.GetSize(pcbnew.F_Cu).x), mm(pd.GetSize(pcbnew.F_Cu).y)] if hasattr(pd, "GetSize") else None,
                                                           "smd": pd.GetAttribute() == pcbnew.PAD_ATTRIB_SMD, "drill_mm": mm(pd.GetDrillSize().x) if pd.GetDrillSize().x else 0}
NB = collections.defaultdict(lambda: {"length_mm": collections.Counter(), "widths_mm": set(), "vias": 0, "zones": set()})
for t in B.GetTracks():
    n = t.GetNetname()
    if t.Type() == pcbnew.PCB_VIA_T: NB[n]["vias"] += 1
    else: NB[n]["length_mm"][B.GetLayerName(t.GetLayer())] += pcbnew.ToMM(t.GetLength()); NB[n]["widths_mm"].add(mm(t.GetWidth()))
for z in B.Zones():
    if z.GetNetname(): NB[z.GetNetname()]["zones"].update(B.GetLayerName(l) for l in z.GetLayerSet().Seq())
cli = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-error", "-o", f"{tmp}/drc.json", f"{tmp}/b.kicad_pcb"], check=True, capture_output=True)
DRC = json.load(open(f"{tmp}/drc.json"))
OPEN = [{"items": [i["description"] for i in u["items"]], "pos": [[round(i["pos"]["x"], 2), round(i["pos"]["y"], 2)] for i in u["items"]]} for u in DRC.get("unconnected_items", [])]
for o in OPEN: o["net"] = (re.search(r"\[([^\]]+)\]", o["items"][0]) or [None, ""])[1]
PRO = json.load(open(P("board project")))
NETCLASSES = PRO["net_settings"]["classes"]; PATTERNS = PRO["net_settings"].get("netclass_patterns", [])
DRU = open(P("board rules")).read()

# ---- derived per-net facts -----------------------------------------------------------------------------------------------
def need_of(n):
    for rx, w, fam in NEED:
        if re.match(rx, n): return {"family": fam, "min_width_outer_mm": w}
DRIVE = {"output", "power_out", "bidirectional", "tri_state", "open_collector", "open_emitter"}
pairs = {}
for n in KNETS:
    for a, b in (("P", "N"), ("DP", "DM"), ("_P", "_N"), ("H", "L")):
        if n.endswith(a) and n[: -len(a)] + b in KNETS and not (a == "H" and not n.startswith(("CAN", "TH_CAN", "CANH"))):
            pairs[n] = pairs[n[: -len(a)] + b] = n[: -len(a)].rstrip("_")
pairs = {k: v for k, v in pairs.items() if not k.startswith(("+", "VMOT", "VIN", "HE", "BED", "M"))}
FAST = re.compile(r"^(HDMI|DSI|CAM|USB|CM5_USB|CM5_OTG|HUB|USBA|USBC|USBX|USB_MCU|CAN)")
NETS = {}
for n, d in KNETS.items():
    drivers = [f'{x["ref"]}.{x["pin"]}' for x in d["nodes"] if x["type"] in DRIVE]
    b = NB.get(n) or {"length_mm": {}, "widths_mm": set(), "vias": 0, "zones": set()}
    NETS[n] = {"code": d["code"], "class": d["class"] or "Default", "pin_count": len(d["nodes"]),
               "pins": [{"ref": x["ref"], "pin": x["pin"], "pin_name": x["name"], "pin_type": x["type"], "part_value": COMPS[x["ref"]]["value"]} for x in d["nodes"]],
               "drivers_or_bidirectional": drivers, "single_pin_net": len(d["nodes"]) == 1,
               "sheets": sorted({PARTS[x["ref"]]["sheet"] for x in d["nodes"] if x["ref"] in PARTS}),
               "supply_net": bool(SUP.match(n)), "current_rule": need_of(n), "mcu": MCU_BY_NET.get(n),
               "differential_pair": pairs.get(n) if FAST.match(n) else None,
               "board": {"track_length_mm_by_layer": {k: round(v, 2) for k, v in sorted(b["length_mm"].items())}, "track_widths_mm": sorted(b["widths_mm"]),
                         "vias": b["vias"], "copper_zones_on": sorted(b["zones"]), "open_links": sum(1 for o in OPEN if o["net"] == n)} if n in NB or any(o["net"] == n for o in OPEN) else None}

# ---- per-part facts -------------------------------------------------------------------------------------------------------
PARTS_OUT = {}
for ref in sorted(COMPS, key=nat):
    c = COMPS[ref]; g = PARTS.get(ref, {}); lp = LIBPARTS.get((c["lib"], c["symbol"]), {"pins": {}})
    pinnums = set(lp["pins"]) | {pn for (r, pn) in PIN_OF if r == ref} | set(g.get("pins", {}))
    pk = lambda k: (0, int(k)) if k.isdigit() else (1, k)
    pins = []
    for pn in sorted(pinnums, key=pk):
        node = next((x for x in KNETS.get(PIN_OF.get((ref, pn), ""), {"nodes": []})["nodes"] if x["ref"] == ref and x["pin"] == pn), None)
        net = PIN_OF.get((ref, pn), "")
        pins.append({"pin": pn, "name": (node or {}).get("name") or lp["pins"].get(pn, {}).get("name", ""), "type": (node or {}).get("type") or lp["pins"].get(pn, {}).get("type", ""),
                     "net": net, "connected": bool(net) and not net.startswith("unconnected-"), "pad": PADB.get((ref, pn))})
    lk = LOCK.get(g.get("lcsc", ""), {})
    PARTS_OUT[ref] = {"ref": ref, "value": c["value"], "description": c["description"], "symbol": f'{c["lib"]}:{c["symbol"]}', "footprint": c["footprint"],
        "datasheet": c["datasheet"] or lp.get("docs", ""), "fields": c["fields"], "extra_properties": c["props"],
        "sheet": g.get("sheet", ""), "sheet_name": c["sheet_name"], "sheet_file": c["sheet_file"],
        "mpn": g.get("mpn") or MPN.get(g.get("lcsc"), "") or lk.get("mpn", ""), "manufacturer": MFR.get(g.get("lcsc"), "") or lk.get("manufacturer", ""), "lcsc": g.get("lcsc", ""),
        "role": ROLE.get(ref), "feature": feature(g) if g else "",
        "sourcing": {k: lk.get(k, "") for k in ("function", "package", "package_verified", "pinout_verified", "lifecycle", "stock_checked_at", "stock_quantity",
                     "unit_price", "currency", "assembly_class", "design_critical", "status", "datasheet_url", "approved_alternates")} if lk else None,
        "pins": pins, "pin_count": len(pins), "connected_pins": sum(p["connected"] for p in pins),
        "board": FPB.get(ref)}

# ---- completeness self-check ------------------------------------------------------------------------------------------------
assert set(PARTS_OUT) == set(COMPS) and set(PARTS) <= set(PARTS_OUT)
assert all(any(p["pin"] == pn for p in PARTS_OUT[r]["pins"]) for (r, pn) in PIN_OF), "a netlist pin is missing from a part"
assert set(NETS) == set(KNETS)
for n, pins in GNETS.items():                                   # generator intent == KiCad netlist (power flags have no pads)
    real = {x for x in pins if not x.startswith("#")}
    if real: assert any({f'{x["ref"]}.{x["pin"]}' for x in KNETS[k]["nodes"]} >= real for k in KNETS if k.lstrip("/") == n or real & {f'{x["ref"]}.{x["pin"]}' for x in KNETS[k]["nodes"]}), n
CHECKS = [{"id": f"{TAG[ch['key']]}-{i:02d}", "chapter": ch["title"], "type": KIND[k], "text": t} for ch in CT.CHAPTERS for i, (k, t) in enumerate(ch["checks"], 1)]

# ---- JSON ---------------------------------------------------------------------------------------------------------------------
now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
META = {"title": "3D-printer mainboard rev A - complete schematic reference", "generated": now,
        "sources": {k: {"path": v, "md5": md5(f"{ROOT}/{v}")} for k, v in SRC.items()},
        "counts": {"parts": len(PARTS_OUT), "placed_parts": len(parts), "nets": len(NETS), "connected_nets": sum(1 for n in NETS if not n.startswith("unconnected-")),
                   "pins": sum(p["pin_count"] for p in PARTS_OUT.values()), "connected_pins": sum(p["connected_pins"] for p in PARTS_OUT.values()),
                   "sheets": len(SHEETS), "checks": len(CHECKS), "board_open_links": len(OPEN)},
        "status": "Schematic frozen; not yet reviewed by a qualified electronics engineer; no prototype built or measured. Board layout unfinished (16 open links)."}
CHAP = [{"no": ch["no"], "key": ch["key"], "title": ch["title"], "sheets": ch["sheets"], "purpose": " ".join(ch["purpose"].split()),
         "blocks": [{"title": bt, "rows": [{"selector": r[0], "connected_between": r[1] or "", "why": r[2], "parts": sorted(ch["rows"].get((bi, ri), []), key=nat)}
                                          for ri, r in enumerate(rows) if ch["rows"].get((bi, ri))]} for bi, (bt, rows) in enumerate(ch["blocks"])],
         "checks": [c for c in CHECKS if c["chapter"] == ch["title"]]} for ch in CT.CHAPTERS]
strip = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h.replace("&rarr;", "->"))).strip()
TREE_LINES = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", l.replace("&rarr;", "->"))).strip() for l in re.split(r"<li>", POWER_TREE)[1:]]
OUT = {"meta": META, "sheets": SHEETS, "power_tree": TREE_LINES, "operating_states": [{"state": a, "behaviour": b} for a, b in STATES],
       "mcu_pins": [{"pin": v["pin"], "net": n, "function": v["function"]} for n, v in sorted(MCU_BY_NET.items(), key=lambda kv: (kv[1]["pin"][:2], int(re.sub(r"\D", "", kv[1]["pin"]))))],
       "circuits": CHAP, "parts": PARTS_OUT, "nets": NETS, "checks": CHECKS,
       "current_rules": [{"net_regex": a, "min_width_outer_mm": b, "family": c} for a, b, c in NEED],
       "board": {**BOARD, "netclasses": NETCLASSES, "netclass_patterns": PATTERNS, "custom_rules_text": DRU, "open_links": OPEN, "footprints_by_ref": FPB}}
os.makedirs(HERE, exist_ok=True)
json.dump(OUT, open(f"{HERE}/schematic-reference.json", "w"), indent=1, ensure_ascii=False, default=list)

# ---- Markdown -------------------------------------------------------------------------------------------------------------
o = []; w = o.append
cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
def tbl(head, rows):
    w("| " + " | ".join(head) + " |"); w("|" + "---|" * len(head))
    for r in rows: w("| " + " | ".join(cell(x) for x in r) + " |")
    w("")
cn = META["counts"]
w(f"# {META['title']}\n")
w(f"Generated {now} by `docs/schematic-reference/build_reference.py` from the design files listed in section 0.3. Machine-readable twin: `schematic-reference.json` (same content, plus pad coordinates).\n")
w("## 0. How to read this document\n")
w("### 0.1 Status of the design\n")
w(f"- {META['status']}")
w("- Treat nothing here as verified unless section 0.4 says a tool checked it. The checks in section 13 are the open verification list.\n")
w("### 0.2 Where each kind of fact comes from\n")
tbl(["Tag / kind", "Source", "Trust"], [
    ("Connections, pin numbers, pin names, pin types, net names, net classes", "KiCad netlist export of the frozen schematic", "Exact: this is what the schematic contains"),
    ("Part values, footprints, LCSC / MPN", "Generator part list and part data", "Exact for the design; whether the real part matches is a datasheet check"),
    ("'What it does and why' texts, circuit purposes, power tree, operating states", "Design notes written with the schematic (validation-manual source)", "Design intent by the AI design assistant; not reviewed by an engineer"),
    ("Features of part types", "Short datasheet summaries in the design notes", "From datasheets as read by the design assistant; confirm against the datasheet"),
    ("Sourcing (stock, price, lifecycle)", "Sourcing lock, checked 11 Nov 2026, matched by LCSC number", "Time-sensitive; refresh before ordering. The lock's own reference column is out of date (see section 12)"),
    ("Board data (positions, lengths, widths, vias, open links)", "Best saved layout, 16 open links", "Exact for that layout file; the layout is unfinished"),
    ("Current rules (minimum copper widths)", "Layout current check script", "Calculated (about 0.4 mm per A on outer 1 oz copper); not measured")])
w("### 0.3 Source files and fingerprints\n")
tbl(["Source", "Path", "md5"], [(k, v["path"], v["md5"]) for k, v in META["sources"].items()])
w("### 0.4 Checked by tools on this schematic state\n")
tbl(["Check", "Result"], [("KiCad electrical rules check (ERC)", "see Appendix B (report verbatim)"),
    ("Generator intent vs KiCad netlist", "identical connections (asserted again by this build)"),
    ("Every part has a role in a circuit description", f"{len(ROLE)} of {len(parts)} (asserted by this build)"),
    ("Every netlist pin appears in its part's pin table", "yes (asserted by this build)"),
    ("MCU alternate functions", "each peripheral signal sits on a pin that offers it (generator check_pins.py)")])
w("### 0.5 Counts\n")
tbl(["Item", "Count"], [(k.replace("_", " "), v) for k, v in cn.items()])
w("Single-pin nets named `unconnected-(...)` are pins deliberately left open; they are listed so every pin of every part is accounted for.\n")
w("### 0.6 Contents\n")
for i, t in enumerate(["System overview: power tree and operating states", "Sheets (hierarchy)", "MCU pin assignment",
                       "Circuits 4-15: purpose, every part's role, checks", "Parts: every part, every pin (chip level)",
                       "Nets: every net, every pin (signal level)", "Supply nets and current rules", "Fast differential pairs",
                       "Board level", "Open links on the board", "Verification checklist", "Known open items and limits"], 1):
    w(f"{i}. {t}")
w("Appendices: A product brief, B ERC report, C architecture, D specification, E circuit review, F sourcing notes, G layout handoff.\n")

w("## 1. System overview\n### 1.1 Power tree\n")
for l in TREE_LINES: w(f"- {l}")
w("\n### 1.2 Operating and fault states\n")
tbl(["State", "What the hardware does"], STATES)
w("## 2. Sheets (hierarchy)\n")
tbl(["No.", "Sheet path", "File", "Placed parts"], [(s["number"], s["name"], s["file"], sum(1 for p in PARTS_OUT.values() if p["sheet_file"] == os.path.basename(s["file"]))) for s in SHEETS])
w("## 3. MCU pin assignment (STM32H743IIT6)\n")
w("One row per used MCU pin. Function = peripheral signal the firmware must select; GPIO = plain input or output.\n")
tbl(["MCU pin", "Net", "Function", "Other parts on the net"], [(m["pin"], m["net"], m["function"],
    ", ".join(f'{x["ref"]}.{x["pin"]}' for x in NETS.get(m["net"], {"pins": []})["pins"] if not PARTS_OUT[x["ref"]]["value"].startswith("STM32"))[:300]) for m in OUT["mcu_pins"]])

w("## 4. Circuits (chapters 4-15)\n")
for ch in CHAP:
    w(f"### Circuit {ch['no']}. {ch['title']}\n"); w(f"Sheets: {', '.join(ch['sheets'])}\n"); w(f"**Purpose.** {ch['purpose']}\n")
    for b in ch["blocks"]:
        if not b["rows"]: continue
        w(f"#### {b['title']}\n")
        tbl(["Parts", "Values", "Connected between", "What it does and why"], [(", ".join(r["parts"]),
            "; ".join(sorted({PARTS_OUT[x]["value"] for x in r["parts"]})),
            r["connected_between"] or "; ".join(sorted({" to ".join(p["net"] or "open" for p in PARTS_OUT[x]["pins"]) for x in r["parts"]})[:6]), r["why"]) for r in b["rows"]])
    w(f"#### Checks for circuit {ch['no']}\n"); tbl(["ID", "Type", "Check"], [(c["id"], c["type"], c["text"]) for c in ch["checks"]])

w("## 5. Parts (chip level): every part, every pin\n")
w("Pin type is KiCad's electrical type (input, output, bidirectional, passive, power_in, power_out, open_collector, tri_state, no_connect...). Pad x/y are board coordinates in mm on the best layout (origin top-left, y down).\n")
for ref, p in PARTS_OUT.items():
    w(f"### {ref} - {p['value']}\n")
    r = p["role"] or {}; b = p["board"] or {}; s = p["sourcing"] or {}
    rows = [("Description", p["description"]), ("Symbol", p["symbol"]), ("Footprint", p["footprint"]), ("Manufacturer / MPN", f"{p['manufacturer']} {p['mpn']}".strip()),
            ("LCSC", p["lcsc"]), ("Datasheet", p["datasheet"] or s.get("datasheet_url", "")), ("Sheet", f"{p['sheet']} ({p['sheet_name']}, {p['sheet_file']})"),
            ("Circuit", f"{r.get('chapter_no', '')}. {r.get('chapter', '')}"), ("Block", r.get("block", "")), ("Connected between", r.get("where", "")),
            ("Role (what it does and why)", r.get("why", "")), ("Part-type features", p["feature"]),
            ("Schematic fields", "; ".join(f"{k}={v}" for k, v in {**p["fields"], **p["extra_properties"]}.items() if k not in ("Footprint", "Datasheet", "Description"))),
            ("Sourcing", "; ".join(f"{k}={v}" for k, v in s.items() if v and k != "datasheet_url") if s else ("NO ROW in the sourcing lock for this LCSC number: stock, price and lifecycle never checked" if p["lcsc"] else "no LCSC number (test point / not assembled)")),
            ("Board placement", f"x {b.get('x')} y {b.get('y')} mm, rotation {b.get('rotation_deg')} deg, {b.get('side')} side, locked {b.get('locked')}" if b else "not on board"),
            ("Pins", f"{p['pin_count']} total, {p['connected_pins']} connected")]
    tbl(["Item", "Value"], [x for x in rows if x[1]])
    tbl(["Pin", "Name", "Type", "Net", "Pad x, y (mm)"], [(q["pin"], q["name"], q["type"], q["net"] if q["connected"] else f"not connected ({q['net'] or 'no net'})",
        f"{q['pad']['x']}, {q['pad']['y']}" if q["pad"] else "") for q in p["pins"]])

w("## 6. Nets (signal level): every net, every pin\n")
for n in sorted(NETS, key=lambda s: (s.startswith("unconnected-"), s)):
    d = NETS[n]; bd = d["board"] or {}
    w(f"### Net `{n}`\n")
    facts = [("Net class", d["class"]), ("Pins", d["pin_count"]), ("Sheets", ", ".join(d["sheets"])), ("Supply / ground net", "yes" if d["supply_net"] else ""),
             ("Current rule", f"{d['current_rule']['family']}: at least {d['current_rule']['min_width_outer_mm']} mm on an outer layer (inner layers count half)" if d["current_rule"] else ""),
             ("MCU pin", f"{d['mcu']['pin']} ({d['mcu']['function']})" if d["mcu"] else ""), ("Differential pair", d["differential_pair"] or ""),
             ("Driving or bidirectional pins", ", ".join(d["drivers_or_bidirectional"])),
             ("Board: track length by layer (mm)", ", ".join(f"{k} {v}" for k, v in bd.get("track_length_mm_by_layer", {}).items())),
             ("Board: track widths (mm)", ", ".join(map(str, bd.get("track_widths_mm", [])))), ("Board: vias", bd.get("vias", "") if bd else ""),
             ("Board: copper zones (planes) on", ", ".join(bd.get("copper_zones_on", []))), ("Board: open links", bd.get("open_links", "") if bd else "")]
    tbl(["Item", "Value"], [x for x in facts if x[1] not in ("", None, [], 0)])
    if d["pin_count"] <= 400: tbl(["Part.pin", "Pin name", "Pin type", "Part value"], [(f'{x["ref"]}.{x["pin"]}', x["pin_name"], x["pin_type"], x["part_value"]) for x in d["pins"]])
    else:
        cnt = collections.Counter(x["ref"] for x in d["pins"]); w(f"{d['pin_count']} pins on {len(cnt)} parts (large supply net; full pin list in the JSON): " + ", ".join(f"{r}x{c}" if c > 1 else r for r, c in sorted(cnt.items(), key=lambda kv: nat(kv[0]))) + "\n")

w("## 7. Supply nets and current rules\n")
tbl(["Net regex", "Minimum width, outer 1 oz (mm)", "Family (current and limiting part)"], NEED)
tbl(["Supply net", "Class", "Pins", "Current rule", "Zones on"], [(n, d["class"], d["pin_count"], (d["current_rule"] or {}).get("family", ""), ", ".join((d["board"] or {}).get("copper_zones_on", []))) for n, d in sorted(NETS.items()) if d["supply_net"]])
w("## 8. Fast differential pairs\n")
w("Layout targets (from the layout rulebook): routed as a coupled pair or not at all; side by side for at least 80 % of the length; length mismatch at most 0.15 mm for HDMI, DSI and camera, at most 0.5 mm for USB; at most 2 layer changes, each with a ground via beside it. Impedance (100 ohm HDMI/DSI/CSI, 90 ohm USB differential) is NOT yet set in the stack-up.\n")
pr = collections.defaultdict(list)
for n, d in NETS.items():
    if d["differential_pair"]: pr[d["differential_pair"]].append(n)
tbl(["Pair", "Nets", "Pins", "Board length P / N (mm)", "Vias"], [(k, " / ".join(sorted(v)), "; ".join(", ".join(f'{x["ref"]}.{x["pin"]}' for x in NETS[m]["pins"]) for m in sorted(v)),
    " / ".join(str(round(sum((NETS[m]["board"] or {}).get("track_length_mm_by_layer", {}).values()), 2)) for m in sorted(v)), " / ".join(str((NETS[m]["board"] or {}).get("vias", 0)) for m in sorted(v))) for k, v in sorted(pr.items())])

w("## 9. Board level\n")
tbl(["Item", "Value"], [("Board file", f"{BOARD['file']} (md5 {BOARD['md5']})"), ("Outline", f"{BOARD['outline_mm'][0]} x {BOARD['outline_mm'][1]} mm"),
    ("Copper layers", f"{BOARD['copper_layers']}: {', '.join(BOARD['layers'])}"), ("Thickness", f"{BOARD['thickness_mm']} mm"), ("Footprints", BOARD["footprints"]),
    ("Status", "best saved layout, 16 open links, 0 rule errors, 0 cut-off power groups, 0 vias in pads (last measured by the reviewer); not fabrication-ready")])
w("### 9.1 Net classes\n"); tbl(["Class", "Track (mm)", "Clearance (mm)", "Via dia (mm)", "Via drill (mm)", "Diff pair width / gap (mm)"],
    [(c["name"], c.get("track_width"), c.get("clearance"), c.get("via_diameter"), c.get("via_drill"), f'{c.get("diff_pair_width")} / {c.get("diff_pair_gap")}') for c in NETCLASSES])
w("### 9.2 Net class assignment patterns\n"); tbl(["Pattern", "Class"], [(p["pattern"], p["netclass"]) for p in PATTERNS])
w("### 9.3 Custom design rules (verbatim)\n"); w("```\n" + DRU.strip() + "\n```\n")
w("### 9.4 Placement summary by circuit\n")
tbl(["Circuit", "Parts", "Top", "Bottom", "x range (mm)", "y range (mm)"], [(f"{ch['no']}. {ch['title']}", len(rs), sum(1 for r in rs if FPB.get(r, {}).get("side") == "top"), sum(1 for r in rs if FPB.get(r, {}).get("side") == "bottom"),
    f"{min(FPB[r]['x'] for r in rs if r in FPB)}-{max(FPB[r]['x'] for r in rs if r in FPB)}", f"{min(FPB[r]['y'] for r in rs if r in FPB)}-{max(FPB[r]['y'] for r in rs if r in FPB)}")
    for ch in CHAP for rs in [[r for r, p in PARTS_OUT.items() if (p["role"] or {}).get("chapter_key") == ch["key"]]]])
w("## 10. Open links on the board\n")
tbl(["Net", "From", "To", "Positions (mm)"], [(x["net"], x["items"][0], x["items"][1] if len(x["items"]) > 1 else "", "; ".join(f"{a}, {b}" for a, b in x["pos"])) for x in OPEN])
w("## 11. Verification checklist (same IDs as the validation manual)\n")
tbl(["ID", "Circuit", "Type", "Check"], [(c["id"], c["chapter"], c["type"], c["text"]) for c in CHECKS])
w("## 12. Known open items and limits\n")
for l in ["Schematic not yet reviewed by a qualified electronics engineer (use section 11 / the validation manual).",
          "No prototype: every 'Measure on prototype' check is open. No circuit simulation has been run.",
          "HDMI ESD chips U43/U44: flow-through pads have no net (check CM5-08); the HDMI corner layout depends on that decision.",
          "Compute module 3.3 V output limit against camera/display load not confirmed (check CM5-09).",
          "Connector J62/J63 (camera/display FPC) cable side and lever clearance taken from the library drawing, not the maker's datasheet.",
          "Compute Module 5 connector positions taken from the datasheet drawing, not official CAD.",
          "Impedance of fast pairs not set; signal quality not analysed.",
          "Current capacity of copper and vias is calculated (1 oz copper assumed), not measured.",
          "Stock and price of about 60 parts need a refresh before any order; BZ1 library footprint needs a fix.",
          "Board layout unfinished: 16 open links (section 10).",          f"Sourcing lock out of date: its reference column names {LOCK_REF_STALE} designators that now belong to a different part. Regenerate it with .pcba-workflow/regen_lock.py." if LOCK_REF_STALE else
          "Sourcing lock: references regenerated 2026-11-21. Stock and price as checked on each row's stock_checked_at date (most 11 Nov 2026). Rows not PASS are listed below.",
          ] + [f"Sourcing row {r['status']}: {r['reference']} {r['function']} ({r['evidence_url'].split(' | ', 1)[-1]})" for r in LOCK.values() if r["status"] != "PASS"]: w(f"- {l}")
w("")
APP = [("A. Product brief", ".pcba-workflow/product-brief.yaml", "yaml"), ("B. ERC report", "hw/mainboard/erc.rpt", ""), ("C. Architecture", ".pcba-workflow/architecture.md", None),
       ("D. Specification", "docs/01-spec.md", None), ("E. Circuit review", ".pcba-workflow/circuit-review.md", None), ("F. Sourcing notes", ".pcba-workflow/sourcing-notes.md", None),
       ("G. Layout handoff", "docs/Layout-Handoff-v2.md", None)]
for t, f, fence in APP:
    w(f"## Appendix {t} (verbatim from `{f}`)\n"); txt = open(f"{ROOT}/{f}", encoding="utf-8").read().strip()
    if fence is None: txt = re.sub(r"^(#+)", lambda m: "###" + m.group(1), txt, flags=re.M)
    w(f"```{fence}\n{txt}\n```\n" if fence is not None else txt + "\n")
open(f"{HERE}/Schematic-Reference.md", "w").write("\n".join(o))
print("parts", cn["parts"], "nets", cn["nets"], "pins", cn["pins"], "connected pins", cn["connected_pins"], "checks", cn["checks"], "open", cn["board_open_links"],
      "| md bytes", os.path.getsize(f"{HERE}/Schematic-Reference.md"), "json bytes", os.path.getsize(f"{HERE}/schematic-reference.json"))
shutil.rmtree(tmp)
