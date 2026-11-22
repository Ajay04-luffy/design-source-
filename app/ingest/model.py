"""Design model built from the KiCad sources only: a fresh `kicad-cli sch export netlist` of the schematic plus the
board file. Rules run on this model, so a bug injected into .kicad_sch / .kicad_pcb (mutation tests) reaches them.
schematic-reference.json is used elsewhere for enrichment and cross-checks only."""
import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field

from app.ingest import kicad

OVERBAR = re.compile(r"~\{([^}]*)\}")
SUBSCRIPT = re.compile(r"_\{([^}]*)\}")


@dataclass
class Model:
    parts: dict = field(default_factory=dict)       # ref -> {value, footprint, sheet, fields}
    pins: list = field(default_factory=list)        # {ref, pin, name, type, net}
    nets: dict = field(default_factory=dict)        # name -> {cls, nodes: [(ref, pin)]}
    sheets: list = field(default_factory=list)      # {number, name, file}
    footprints: dict = field(default_factory=dict)  # ref -> {value, footprint, x, y, rot, side}
    pads: dict = field(default_factory=dict)        # "ref.pad" -> {x, y, net}
    tracks: list = field(default_factory=list)      # {net, layer, width, x1, y1, x2, y2}
    vias: list = field(default_factory=list)        # {net, x, y, size, drill}
    zones: list = field(default_factory=list)       # {net, layer, polygons: [[(x, y), ...]]} (filled copper)
    has_stackup: bool = False

    def pins_on(self, net):
        return [p for p in self.pins if p["net"] == net]

    def pins_of(self, ref):
        return [p for p in self.pins if p["ref"] == ref]


def export_netlist(sch_dir, out):
    """kicad-cli netlist export from a copy of the schematic folder (kicad-cli writes .kicad_prl beside the project)."""
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(sch_dir, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.kicad_prl"))
        p = subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", out, os.path.join(tmp, "mainboard.kicad_sch")],
                           capture_output=True, text=True)
    if not os.path.exists(out):
        raise RuntimeError(f"netlist export failed: {p.stderr[-800:]}")


def parse_netlist_export(path, m):
    net = kicad.read(path)
    sheet_file = {}
    for s in kicad.kids(kicad.kid(net, "design"), "sheet"):
        tb = kicad.kid(s, "title_block")
        name, src = kicad.kid(s, "name")[1], kicad.kid(tb, "source")[1]
        m.sheets.append({"number": kicad.kid(s, "number")[1], "name": name, "file": src})
        sheet_file[name] = src.removesuffix(".kicad_sch")
    for c in kicad.kids(kicad.kid(net, "components"), "comp"):
        fields = {}
        for f in kicad.kids(kicad.kid(c, "fields") or [], "field"):
            name = kicad.kid(f, "name")[1]
            fields[name] = f[2] if len(f) > 2 and isinstance(f[2], str) else ""
        m.parts[kicad.kid(c, "ref")[1]] = {
            "value": kicad.kid(c, "value")[1], "footprint": (kicad.kid(c, "footprint") or [None, ""])[1],
            "sheet": sheet_file.get(kicad.kid(kicad.kid(c, "sheetpath"), "names")[1], ""), "fields": fields}
    # true pin names come from the library parts: KiCad 10's per-node pinfunction appends "_<number>"
    lib_pins = {}
    for lp in kicad.kids(kicad.kid(net, "libparts") or [], "libpart"):
        key = (kicad.kid(lp, "lib")[1], kicad.kid(lp, "part")[1])
        lib_pins[key] = {kicad.kid(p, "num")[1]: (kicad.kid(p, "name") or [None, ""])[1]
                         for p in kicad.kids(kicad.kid(lp, "pins") or [], "pin")}
    comp_lib = {}
    for c in kicad.kids(kicad.kid(net, "components"), "comp"):
        src = kicad.kid(c, "libsource")
        comp_lib[kicad.kid(c, "ref")[1]] = (kicad.kid(src, "lib")[1], kicad.kid(src, "part")[1]) if src else None
    for n in kicad.kids(kicad.kid(net, "nets"), "net"):
        name = kicad.kid(n, "name")[1]
        nodes = []
        for x in kicad.kids(n, "node"):
            ref, pin = kicad.kid(x, "ref")[1], kicad.kid(x, "pin")[1]
            nodes.append((ref, pin))
            lib = lib_pins.get(comp_lib.get(ref), {})
            pname = lib[pin] if pin in lib else (kicad.kid(x, "pinfunction") or [None, ""])[1]
            # KiCad markup: ~{CS} -> /CS (active-low, as in the checks); V_{DD} -> VDD (subscript)
            pname = "" if pname == "~" else SUBSCRIPT.sub(r"\1", OVERBAR.sub(r"/\1", pname))
            m.pins.append({"ref": ref, "pin": pin, "name": pname,
                           "type": (kicad.kid(x, "pintype") or [None, ""])[1], "net": name})
        m.nets[name] = {"cls": (kicad.kid(n, "class") or [None, None])[1], "nodes": nodes}


def rotate(x, y, deg):
    """KiCad footprint rotation: counter-clockwise on screen, with y pointing down."""
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def xy(node):
    a = kicad.kid(node, "at")
    return float(a[1]), float(a[2]), float(a[3]) if len(a) > 3 else 0.0


def parse_board(path, m):
    pcb = kicad.read(path)
    m.has_stackup = kicad.kid(kicad.kid(pcb, "setup") or [], "stackup") is not None
    for fp in kicad.kids(pcb, "footprint"):
        ref = kicad.prop(fp, "Reference")
        fx, fy, frot = xy(fp)
        m.footprints[ref] = {"value": kicad.prop(fp, "Value"), "footprint": fp[1], "x": fx, "y": fy, "rot": frot,
                             "side": "bottom" if (kicad.kid(fp, "layer") or [None, ""])[1] == "B.Cu" else "top"}
        for pad in kicad.kids(fp, "pad"):
            px, py, pang = xy(pad)
            dx, dy = rotate(px, py, frot)
            n = kicad.kid(pad, "net")
            size = kicad.kid(pad, "size")
            layers = (kicad.kid(pad, "layers") or ["layers"])[1:]
            m.pads[f"{ref}.{pad[1]}"] = {"x": round(fx + dx, 4), "y": round(fy + dy, 4), "net": n[-1] if n else None,
                                         "w": float(size[1]) if size else 0.0, "h": float(size[2]) if size else 0.0,
                                         "angle": pang,  # KiCad stores the pad's absolute orientation
                                         "kind": pad[2], "shape": pad[3] if len(pad) > 3 else "",
                                         "layers": layers, "footprint": fp[1]}
    for s in kicad.kids(pcb, "segment"):
        st, en = kicad.kid(s, "start"), kicad.kid(s, "end")
        m.tracks.append({"net": (kicad.kid(s, "net") or [None, None])[-1], "layer": kicad.kid(s, "layer")[1],
                         "width": float(kicad.kid(s, "width")[1]), "x1": float(st[1]), "y1": float(st[2]),
                         "x2": float(en[1]), "y2": float(en[2])})
    for z in kicad.kids(pcb, "zone"):
        net = (kicad.kid(z, "net") or [None, None])[-1]
        if not net or kicad.kid(z, "keepout"):
            continue
        fills = kicad.kids(z, "filled_polygon")
        for fp in fills:
            layer = kicad.kid(fp, "layer")[1]
            pts = [(float(p[1]), float(p[2])) for p in kicad.kids(kicad.kid(fp, "pts"), "xy")]
            m.zones.append({"net": net, "layer": layer, "polygon": pts})
    for v in kicad.kids(pcb, "via"):
        x, y, _ = xy(v)
        m.vias.append({"net": (kicad.kid(v, "net") or [None, None])[-1], "x": x, "y": y,
                       "size": float(kicad.kid(v, "size")[1]), "drill": float(kicad.kid(v, "drill")[1])})


def build_model(root):
    """root = a design package folder (design-source layout: hw/mainboard/*.kicad_sch, hw/v2/mainboard.kicad_pcb)."""
    m = Model()
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "export.net")
        export_netlist(os.path.join(root, "hw/mainboard"), out)
        parse_netlist_export(out, m)
    parse_board(os.path.join(root, "hw/v2/mainboard.kicad_pcb"), m)
    return m
