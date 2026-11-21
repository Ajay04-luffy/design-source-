"""Minimal KiCad schematic generator (source of truth for the mainboard schematic).

Every pin of every part must be given a net or declared no-connect; build fails otherwise.
Connectivity is by global label at each pin end (netlist-style sheets; drawing clean-up is a later stage).
"""
import re, uuid, os, json

KICAD_SYM = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"
PROJECT = "mainboard"
NS = uuid.UUID("6f1d0c4e-0000-4000-8000-000000000001")
def uid(*k): return str(uuid.uuid5(NS, "/".join(map(str, k))))

CUSTOM = "mainboard"          # project symbol library (written to <outdir>/mainboard.kicad_sym)
CUSTOM_SYMS = {}
CUSTOM_FPS = {}            # project footprints: name -> .kicad_mod text
KICAD_FP = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"

def _pin(etype, x, y, ang, name, num, length=2.54, hide=False):
    return (f'(pin {etype} line (at {x} {y} {ang}) (length {length}){" (hide yes)" if hide else ""} '
            f'(name "{name}" (effects (font (size 1.27 1.27)))) (number "{num}" (effects (font (size 1.27 1.27)))))')

def box_symbol(name, left, right, ref="U"):
    """Register a rectangular symbol. left/right: lists of (number, name, electrical_type)."""
    n = max(len(left), len(right)); h = n * 2.54 + 2.54; w = 10.16 + 1.5 * max([len(p[1]) for p in left + right] + [4]) * 1.27
    w = round(w / 5.08 + 0.5) * 5.08; top = round((n - 1) / 2) * 2.54
    pins = "".join(_pin(t, -w / 2 - 2.54, top - i * 2.54, 0, nm, no) for i, (no, nm, t) in enumerate(left))
    pins += "".join(_pin(t, w / 2 + 2.54, top - i * 2.54, 180, nm, no) for i, (no, nm, t) in enumerate(right))
    CUSTOM_SYMS[name] = (f'(symbol "{name}" (exclude_from_sim no) (in_bom yes) (on_board yes)'
        f'(property "Reference" "{ref}" (at 0 {top + 5.08} 0) (effects (font (size 1.27 1.27))))'
        f'(property "Value" "{name}" (at 0 {top + 3.0} 0) (effects (font (size 1.27 1.27))))'
        f'(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))'
        f'(property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))'
        f'(symbol "{name}_0_1" (rectangle (start {-w/2} {top + 2.54}) (end {w/2} {top + 2.54 - h}) (stroke (width 0.254) (type default)) (fill (type background))))'
        f'(symbol "{name}_1_1" {pins}))')
    return name

def renumbered(name, lib, base, mapping):
    """Register a copy of an official symbol with pin numbers changed. mapping: old number -> list of new numbers (extra ones stacked)."""
    blk = _find_symbol(lib, base).replace(f'"{base}', f'"{name}')
    out = []; i = 0; seen = set()
    while True:                                          # walk every pin block; rewrite the ones whose number is in the mapping
        j = blk.find("(pin ", i)
        if j < 0: out.append(blk[i:]); break
        pb = _block(blk, j); num = re.search(r'\(number "([^"]*)"', pb).group(1)
        out.append(blk[i:j])
        if num in mapping:
            seen.add(num); out.append("".join(pb.replace(f'(number "{num}"', f'(number "{n}"') for n in mapping[num]))
        else: out.append(pb)
        i = j + len(pb)
    if seen != set(mapping): raise KeyError(f"{base}: pins not found {set(mapping) - seen}")
    blk = "".join(out)
    CUSTOM_SYMS[name] = blk
    return name

_pwr = {}
def power_symbol(net):
    """Power symbol for a rail: the official one when it exists, otherwise a project copy of power:+24V named after the rail."""
    if net not in _pwr:
        try: _pwr[net] = SymDef.get("power", net)
        except KeyError:
            CUSTOM_SYMS[net] = _find_symbol("power", "+24V").replace('"+24V', f'"{net}')
            _pwr[net] = SymDef.get(CUSTOM, net)
    return _pwr[net]

_lib_text = {}
def _lib(lib):
    if lib not in _lib_text:
        path = lib if lib.endswith(".kicad_sym") else f"{KICAD_SYM}/{lib}.kicad_sym"
        _lib_text[lib] = open(path).read()
    return _lib_text[lib]

def _block(text, start):
    d = 0; j = start; instr = False
    while j < len(text):
        c = text[j]
        if c == '"' and text[j-1] != "\\": instr = not instr
        elif not instr:
            if c == "(": d += 1
            elif c == ")":
                d -= 1
                if d == 0: return text[start:j+1]
        j += 1
    raise ValueError("unbalanced")

def _find_symbol(lib, name):
    if lib == CUSTOM: return CUSTOM_SYMS[name]
    t = _lib(lib)
    i = t.find(f'(symbol "{name}"')
    if i < 0: raise KeyError(f"{lib}:{name} not found")
    return _block(t, i)

class SymDef:
    """Symbol definition flattened (extends resolved) and renamed to lib_id."""
    cache = {}
    def __init__(self, lib, name, libname=None):
        libname = libname or os.path.basename(lib).replace(".kicad_sym", "")
        self.lib_id = f"{libname}:{name}"
        blk = _find_symbol(lib, name)
        ext = re.search(r'\(extends "([^"]+)"\)', blk)
        if ext:
            parent = _find_symbol(lib, ext.group(1))
            pn = ext.group(1)
            # flatten: parent's graphics/pins with the child's own properties (matches KiCad's flattened library copy)
            def props(b):
                out = []; i = b.find('(property "')
                while i >= 0:
                    pb = _block(b, i); out.append(pb); i = b.find('(property "', i + len(pb))
                return out
            body = parent
            for pb in props(parent): body = body.replace(pb, "", 1)
            body = body.replace(f'"{pn}_', f'"{name}_')
            body = re.sub(r'\(symbol "%s"' % re.escape(pn), f'(symbol "{name}"', body, count=1)
            k = body.find(f'(symbol "{name}_')
            blk = body[:k] + "\n".join(props(blk)) + "\n" + body[k:]
        self.text = re.sub(r'\(symbol "%s"' % re.escape(name), f'(symbol "{self.lib_id}"', blk, count=1)
        self.pins = []   # (unit, number, name, x, y, angle, etype)
        for um in re.finditer(r'\(symbol "%s_(\d+)_(\d+)"' % re.escape(name), blk):
            if um.group(2) not in ("0", "1"): continue          # skip alternate (De Morgan) body style
            ub = _block(blk, um.start())
            for pm in re.finditer(r'\(pin (\S+) \S+\s*\(at ([-\d.]+) ([-\d.]+)(?: (\d+))?\)', ub):
                pb = _block(ub, pm.start())
                nm = re.search(r'\(name "([^"]*)"', pb).group(1)
                no = re.search(r'\(number "([^"]*)"', pb).group(1)
                self.pins.append((int(um.group(1)), no, nm, float(pm.group(2)), float(pm.group(3)), int(pm.group(4) or 0), pm.group(1)))
        self.units = sorted({p[0] for p in self.pins if p[0] > 0}) or [1]
        self.pins = [((self.units[0] if p[0] == 0 else p[0]),) + p[1:] for p in self.pins]   # common pins belong to first unit
        self.ubox = {}
        for u in self.units:
            xs = [p[3] for p in self.pins if p[0] == u] or [0]; ys = [p[4] for p in self.pins if p[0] == u] or [0]
            self.ubox[u] = (min(xs), min(ys), max(xs), max(ys))
        self.bbox = self.ubox[self.units[0]]
    @classmethod
    def get(cls, lib, name):
        k = (lib, name)
        if k not in cls.cache: cls.cache[k] = cls(lib, name)
        return cls.cache[k]

def _norm(s): return re.sub(r"[^A-Z0-9]", "", s.upper())

class Part:
    def __init__(self, sheet, sd, ref, value, fp, fields, at):
        self.sheet, self.sd, self.ref, self.value, self.fp, self.fields, self.at = sheet, sd, ref, value, fp, fields, at
        self.conn = {}   # pin number -> net or None (NC)
    def net(self, _map=None, **kw):
        """Assign nets by pin number or pin name (a name applies to every pin with that name)."""
        for k, v in {**(_map or {}), **kw}.items():
            k = str(k)
            nums = [p[1] for p in self.sd.pins if p[1] == k] or [p[1] for p in self.sd.pins if p[2] == k] \
                or [p[1] for p in self.sd.pins if _norm(p[2]) == _norm(k)]
            if not nums: raise KeyError(f"{self.ref}: no pin '{k}' in {self.sd.lib_id}; pins: {sorted({p[2] for p in self.sd.pins})}")
            for n in nums:
                if n in self.conn and self.conn[n] != v: raise ValueError(f"{self.ref} pin {n} assigned twice ({self.conn[n]} / {v})")
                self.conn[n] = v
        return self
    def nc(self, *keys): return self.net({k: None for k in keys})

class Sheet:
    def __init__(self, design, name, title):
        self.design, self.name, self.title = design, name, title
        self.parts = []; self.cur = [25.4, 25.4]; self.rowh = 0; self.width = 520
        self.mwires, self.mlabels, self.mjuncs, self.manual_h = [], [], [], 0.0     # hand-placed blocks (top band of the sheet)
    def part(self, lib, sym, ref, value=None, fp="", at=None, **fields):
        sd = SymDef.get(lib, sym)
        if ref in self.design.refs: raise ValueError(f"duplicate reference {ref}")
        self.design.refs.add(ref)
        big = len(sd.pins) > 3; mx = 33.02 if big else 6.35; my = 33.02 if big else 25.4
        g = lambda v: round(v / 2.54) * 2.54; at = {}
        for u in sd.units:
            x0, y0, x1, y1 = sd.ubox[u]; w = (x1 - x0) + 2 * mx; h = (y1 - y0) + 2 * my
            if self.cur[0] + w > self.width: self.cur = [25.4, self.cur[1] + self.rowh + 5.08]; self.rowh = 0
            at[u] = (g(self.cur[0] - x0 + mx), g(self.cur[1] + y1 + my))
            self.cur[0] += w; self.rowh = max(self.rowh, h)
        if fp: self.design.fps.add(fp)
        p = Part(self, sd, ref, value or sym, fp, fields, at); self.parts.append(p); return p
    # ---- hand-placed drawing: used where the circuit topology should be visible (bridges, input stages) ----
    def place(self, part, x, y, rot=0, group=None):
        part.group = group or getattr(part, "group", None) or "manual"
        part.manual = True; part.rot = rot; part.at = {u: (round(x, 4), round(y, 4)) for u in part.sd.units}; return part
    def pinpos(self, part, key):
        from layout import tx
        q = next(q for q in part.sd.pins if q[1] == str(key) or q[2] == str(key))
        x, y = part.at[q[0]]; dx, dy = tx(part.rot, q[3], q[4]); return (round(x + dx, 4), round(y + dy, 4))
    def mwire(self, *pts):
        for a, b in zip(pts, pts[1:]):
            if a != b: self.mwires.append(((round(a[0], 4), round(a[1], 4)), (round(b[0], 4), round(b[1], 4))))
    def mlabel(self, net, pt, ang=0): self.mlabels.append((net, round(pt[0], 4), round(pt[1], 4), ang))
    def mjunc(self, pt): self.mjuncs.append((round(pt[0], 4), round(pt[1], 4)))

    def newrow(self, gap=10.16):
        self.cur = [25.4, self.cur[1] + self.rowh + gap]; self.rowh = 0
    # two-pin helpers
    def two(self, sym, prefix, value, a, b, fp, lib="Device", **f):
        self.design.count[prefix] = self.design.count.get(prefix, 0) + 1
        return self.part(lib, sym, f"{prefix}{self.design.count[prefix]}", value, fp, **f).net({"1": a, "2": b})
    def R(self, value, a, b, fp="Resistor_SMD:R_0603_1608Metric", **f): return self.two("R", "R", value, a, b, fp, **f)
    def C(self, value, a, b="GND", fp="Capacitor_SMD:C_0603_1608Metric", **f): return self.two("C", "C", value, a, b, fp, **f)
    def D(self, sym, value, k, a, fp, **f): return self.two(sym, "D", value, k, a, fp, **f)
    def L(self, value, a, b, fp, **f): return self.two("L", "L", value, a, b, fp, **f)
    def CP(self, value, plus, minus="GND", fp="", **f): return self.two("C_Polarized", "C", value, plus, minus, fp, **f)
    def led(self, net, color="green", r="10k", rfp="Resistor_SMD:R_0603_1608Metric"):
        n = f"LED_{net.strip('+')}"
        self.R(r, net, n, rfp); return self.D("LED", color, "GND", n, "LED_SMD:LED_0603_1608Metric")
    def auto(self, lib, sym, prefix, value, fp, **f):
        self.design.count[prefix] = self.design.count.get(prefix, 0) + 1
        return self.part(lib, sym, f"{prefix}{self.design.count[prefix]}", value, fp, **f)
    def flag(self, net):
        self.design.count["#FLG"] = self.design.count.get("#FLG", 0) + 1
        return self.part("power", "PWR_FLAG", f"#FLG{self.design.count['#FLG']:02d}", "PWR_FLAG").net({"1": net})

    def render(self, sheet_path):
        from layout import layout_sheet, tx, snap, is_rail, two_terminal, LABELZONE
        d = self.design; cells = layout_sheet(self); g0 = lambda v: round(v / 2.54) * 2.54
        # ---- pack cells into rows --------------------------------------------------------------------------
        slots = {}; order = []
        for c in cells:
            if getattr(c, "anchor", None) is not None:
                for u, at in c.unit_at.items(): c.parts[(c.anchor, u)] = (at[0], at[1], 0)
                del c.parts[c.anchor]
            key = getattr(c, "below", None) if getattr(c, "anchor", None) is None and getattr(c, "below", None) is not None else c
            anchor_cell = next((k for k in order if getattr(k, "anchor", None) is key), None) if key is not c else c
            if anchor_cell is None: anchor_cell = c
            if anchor_cell is c: order.append(c); slots[c] = [c]
            else: slots[anchor_cell].append(c)
        def cbox(c):
            xs, ys = [], []
            for (p1, p2) in c.wires: xs += [p1[0], p2[0]]; ys += [p1[1], p2[1]]
            for (n, x, y, ang) in c.labels:
                L = 3.0 + 1.0 * len(n); dx, dy = {0: (L, 0), 180: (-L, 0), 90: (0, -L), 270: (0, L)}[ang]; xs += [x, x + dx]; ys += [y - 1.5, y + dy, y + 1.5]
            for (n, x, y, dd) in c.pwrs: xs += [x - 4, x + 4]; ys += [y - 6, y + 6]
            for k, (x, y, r) in c.parts.items():
                p, u = k if isinstance(k, tuple) else (k, None)
                big = u is not None
                for q in p.sd.pins:
                    if u is not None and q[0] != u: continue
                    dx, dy = tx(r, q[3], q[4]); m = (LABELZONE if big and q[5] in (0, 180) else 2); my = (14 if big and q[5] in (90, 270) else 3)
                    xs += [x + dx - m, x + dx + m]; ys += [y + dy - my, y + dy + my]
                xs += [x - 3, x + (16 if not big else 3)]; ys += [y - (7 if big else 4), y + 4]
            return min(xs), min(ys), max(xs), max(ys)
        X0, Y0 = 20.32, 25.4 + g0(self.manual_h); cx, cy, rowh = X0, Y0, 0.0; W = self.width * 1.6; maxx = maxy = 0.0
        g = lambda v: round(v / 2.54) * 2.54
        for c in order:
            boxes = [cbox(k) for k in slots[c]]
            w = max(bx[2] - bx[0] for bx in boxes) + 10.16; h = sum(bx[3] - bx[1] + 7.62 for bx in boxes)
            if cx + w > W and cx > X0: cx = X0; cy += rowh + 10.16; rowh = 0.0
            yy = cy
            for k, bx in zip(slots[c], boxes):
                k.off = (g(cx - bx[0]), g(yy - bx[1])); yy += bx[3] - bx[1] + 7.62
            cx += w; rowh = max(rowh, h); maxx = max(maxx, cx); maxy = max(maxy, cy + rowh)
        placed = [(k, tuple(v + k.off[i % 2] for i, v in enumerate(cbox(k)))) for c in order for k in slots[c]]
        for i, (k1, b1) in enumerate(placed):
            for k2, b2 in placed[i + 1:]:
                if b1[0] < b2[2] and b2[0] < b1[2] and b1[1] < b2[3] and b2[1] < b1[3]:
                    nm = lambda k: (getattr(k, "anchor", None) or next(iter(k.parts))).ref if not isinstance(next(iter(k.parts)), tuple) or getattr(k, "anchor", None) else k.anchor.ref
                    print("CELL OVERLAP", self.name, nm(k1), [round(v) for v in b1], nm(k2), [round(v) for v in b2])
        # placement clusters for the PCB: an anchor with the two-terminal parts drawn on its lanes and its decoupling row
        cl = {}; 
        for c in order:
            mem = []
            for k in slots[c]:
                for key in k.parts: mem.append((key[0] if isinstance(key, tuple) else key).ref)
            anc = getattr(c, "anchor", None)
            name = anc.ref if anc is not None else mem[0]
            cl.setdefault(name, {"anchor": anc.ref if anc is not None else None, "members": []})["members"] += [m for m in mem if m not in cl[name]["members"]]
        for p in self.parts:
            if getattr(p, "manual", False): cl.setdefault(f"{self.name}:{p.group}", {"anchor": None, "members": []})["members"].append(p.ref)
        self.clusters = [dict(v, name=k, sheet=self.name) for k, v in cl.items()]
        # ---- emit ------------------------------------------------------------------------------------------
        out = []; libs = {}; wired = set(); npwr = [0]
        def label(net, x, y, ang):
            j = "right" if ang in (180, 270) else "left"
            out.append(f'(global_label "{net}" (shape passive) (at {x} {y} {ang}) (effects (font (size 1.0 1.0)) (justify {j})) (uuid "{uid(self.name,"gl",x,y,ang)}")'
                       f' (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) (effects (font (size 1.0 1.0)) (hide yes))))')
        def power(net, x, y, dd):
            sd = power_symbol(net); libs[sd.lib_id] = sd.text
            gdir = (0, -1) if net == "GND" else (0, 1)
            r = next(r for r in (0, 90, 180, 270) if tx(r, *gdir) == (dd[0], dd[1]))
            npwr[0] += 1; ref = f"#PWR{self.name}{npwr[0]}"
            vx, vy = x + dd[0] * 4.2, y + dd[1] * (4.4 if net == "GND" else 3.8)
            out.append(f'(symbol (lib_id "{sd.lib_id}") (at {x} {y} {r}) (unit 1) (exclude_from_sim no) (in_bom no) (on_board no) (dnp no) (uuid "{uid(self.name,"pwr",x,y)}")'
                       f'(property "Reference" "{ref}" (at {x} {y} 0) (effects (font (size 1.0 1.0)) (hide yes)))'
                       f'(property "Value" "{net}" (at {round(vx,3)} {round(vy,3)} 0) (effects (font (size 1.0 1.0))))'
                       f'(property "Footprint" "" (at {x} {y} 0) (effects (font (size 1.0 1.0)) (hide yes)))(property "Datasheet" "" (at {x} {y} 0) (effects (font (size 1.0 1.0)) (hide yes)))'
                       f'(pin "1" (uuid "{uid(self.name,"pwrpin",x,y)}"))(instances (project "{PROJECT}" (path "{sheet_path}" (reference "{ref}") (unit 1)))))')
        for c in cells:
            ox, oy = c.off; A = lambda pt: (round(pt[0] + ox, 4), round(pt[1] + oy, 4))
            for k, (x, y, r) in c.parts.items():
                p, u = k if isinstance(k, tuple) else (k, None)
                p.rot = r
                if u is None: p.at = {p.sd.units[0]: A((x, y))}; wired.add(p)
                else: p.at = dict(getattr(p, "_at", {})); p.at[u] = A((x, y)); p._at = p.at
            for (p1, p2) in c.wires:
                a1, a2 = A(p1), A(p2)
                out.append(f'(wire (pts (xy {a1[0]} {a1[1]}) (xy {a2[0]} {a2[1]})) (stroke (width 0) (type default)) (uuid "{uid(self.name,"w",a1,a2)}"))')
            for pt in set(c.juncs):
                a1 = A(pt); out.append(f'(junction (at {a1[0]} {a1[1]}) (diameter 0) (color 0 0 0 0) (uuid "{uid(self.name,"j",a1)}"))')
            for (n, x, y, ang) in c.labels: label(n, *A((x, y)), ang)
            for (n, x, y, dd) in c.pwrs: power(n, *A((x, y)), dd)
            for pk in c.done: wired.add(pk)
        mpts = set()
        for (a1, a2) in self.mwires:
            mpts.update((a1, a2)); out.append(f'(wire (pts (xy {a1[0]} {a1[1]}) (xy {a2[0]} {a2[1]})) (stroke (width 0) (type default)) (uuid "{uid(self.name,"mw",a1,a2)}"))')
        for pt in set(self.mjuncs): out.append(f'(junction (at {pt[0]} {pt[1]}) (diameter 0) (color 0 0 0 0) (uuid "{uid(self.name,"mj",pt)}"))')
        for (n, x, y, ang) in self.mlabels: label(n, x, y, ang)
        for p in self.parts:
            libs[p.sd.lib_id] = p.sd.text
            missing = [f"{n}({nm})" for (_, n, nm, *_r) in p.sd.pins if n not in p.conn]
            if missing: raise ValueError(f"{p.ref} ({p.sd.lib_id}): unassigned pins {sorted(set(missing))}")
            r = getattr(p, "rot", 0)
            for u in p.sd.units: out.append(self._symbol(p, u, p.at[u][0], p.at[u][1], sheet_path, r))
            seen = {}
            for (pu, n, nm, px, py, ang, et) in p.sd.pins:
                net = p.conn[n]
                if net is not None: d.nets.setdefault(net, []).append(f"{p.ref}.{n}")
                if p in wired or (p, n) in wired: continue
                x, y = p.at[pu]; dx, dy = tx(r, px, py); ax, ay = round(x + dx, 4), round(y + dy, 4)
                import math
                o = tx(r, -round(math.cos(math.radians(ang))), -round(math.sin(math.radians(ang))))
                if (ax, ay) in mpts: continue                     # connected by a hand-drawn wire
                if (ax, ay) in seen:
                    if seen[(ax, ay)] != net: raise ValueError(f"{p.ref}: stacked pins at {ax},{ay} on different nets")
                    continue
                seen[(ax, ay)] = net
                if net is None: out.append(f'(no_connect (at {ax} {ay}) (uuid "{uid(self.name,"nc",ax,ay)}"))')
                elif is_rail(net) and not p.ref.startswith("#"): power(net, ax, ay, o)
                else: label(net, ax, ay, {(-1, 0): 180, (1, 0): 0, (0, -1): 90, (0, 1): 270}[o])
        pw, ph = max(420.0, g(maxx + 30)), max(297.0, g(maxy + 45))
        return (f'(kicad_sch (version 20250114) (generator "mainboard_gen") (generator_version "9.0") (uuid "{uid("sheet",self.name)}") (paper "User" {pw} {ph})\n'
                f'(title_block (title "{self.title}") (rev "A") (company "Printer mainboard 10x TMC5160"))\n'
                f'(lib_symbols\n' + "\n".join(libs.values()) + "\n)\n" + "\n".join(out) + "\n(embedded_fonts no)\n)\n")

    def _symbol(self, p, unit, x, y, sheet_path, rot=0):
        from layout import tx, two_terminal
        hide = "(hide yes)"
        if "LCSC" not in p.fields:                              # sourcing lock -> schematic fields
            pre = re.match(r"[A-Z#]+", p.ref).group(0)
            m = self.design.partmap.get(f"{pre}|{pre if pre in ('J', 'JP', 'SW') else p.value}|{p.fp.split(':')[-1]}")
            if m: p.fields.update(LCSC=m["code"], MPN=m["mpn"])
        x0, y0, x1, y1 = p.sd.ubox[unit]
        if two_terminal(p):
            v = tx(rot, p.sd.pins[1][3] - p.sd.pins[0][3], p.sd.pins[1][4] - p.sd.pins[0][4]); ta = 0 if rot in (0, 180) else 90
            pos = [(x + 2.3, y - 1.0), (x + 2.3, y + 1.0)] if abs(v[1]) > abs(v[0]) else [(x, y - 3.9), (x, y - 2.4)]
            just = "(justify left)" if abs(v[1]) > abs(v[0]) else ""; fs = "1.0 1.0"
        else:
            pos = [(x, y - y1 - 7.0), (x, y - y1 - 5.0)]; ta = 0; just = ""; fs = "1.27 1.27"
        props = [("Reference", p.ref, ""), ("Value", p.value, ""), ("Footprint", p.fp, hide), ("Datasheet", "", hide)] + [(k, v, hide) for k, v in p.fields.items()]
        ps = "".join(f'(property "{k}" "{v}" (at {round(pos[i][0],3) if i < 2 else x} {round(pos[i][1],3) if i < 2 else y} {ta if i < 2 else 0}) (effects (font (size {fs})) {just if i < 2 else ""} {h}))'
                     for i, (k, v, h) in enumerate(props))
        pins = "".join(f'(pin "{n}" (uuid "{uid(self.name,p.ref,unit,n)}"))' for n in sorted({q[1] for q in p.sd.pins if q[0] == unit}))
        pw = p.ref.startswith("#")
        return (f'(symbol (lib_id "{p.sd.lib_id}") (at {x} {y} {rot}) (unit {unit}) (exclude_from_sim no) (in_bom {"no" if pw else "yes"}) (on_board {"no" if pw else "yes"}) (dnp no)'
                f' (uuid "{uid(self.name,p.ref,unit)}"){ps}{pins}'
                f'(instances (project "{PROJECT}" (path "{sheet_path}" (reference "{p.ref}") (unit {unit})))))')

class Design:
    def __init__(self, outdir):
        self.outdir, self.sheets, self.refs, self.count, self.nets, self.fps = outdir, [], set(), {}, {}, set()
        pm = os.path.join(os.path.dirname(os.path.abspath(__file__)), "parts.json")
        self.partmap = json.load(open(pm)) if os.path.exists(pm) else {}
    def sheet(self, name, title):
        s = Sheet(self, name, title); self.sheets.append(s); return s
    def write(self):
        os.makedirs(self.outdir, exist_ok=True); root = uid("root"); boxes = []
        for i, s in enumerate(self.sheets):
            su = uid("sheetsym", s.name)
            open(f"{self.outdir}/{s.name}.kicad_sch", "w").write(s.render(f"/{root}/{su}"))
            x, y = 25.4 + (i % 4) * 63.5, 25.4 + (i // 4) * 25.4
            boxes.append(f'(sheet (at {x} {y}) (size 50.8 12.7) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0.0)) (uuid "{su}")'
                         f'(property "Sheetname" "{s.title}" (at {x} {y-0.7} 0) (effects (font (size 1.27 1.27)) (justify left bottom)))'
                         f'(property "Sheetfile" "{s.name}.kicad_sch" (at {x} {y+13.3} 0) (effects (font (size 1.27 1.27)) (justify left top)))'
                         f'(instances (project "{PROJECT}" (path "/{root}" (page "{i+2}")))))')
        open(f"{self.outdir}/{PROJECT}.kicad_sch", "w").write(
            f'(kicad_sch (version 20250114) (generator "mainboard_gen") (generator_version "9.0") (uuid "{root}") (paper "A3")\n'
            f'(title_block (title "Printer mainboard 10x TMC5160") (rev "A"))\n(lib_symbols)\n' + "\n".join(boxes) +
            f'\n(sheet_instances (path "/" (page "1")))\n(embedded_fonts no)\n)\n')
        symlibs = sorted({p.sd.lib_id.split(":")[0] for s in self.sheets for p in s.parts})
        open(f"{self.outdir}/{CUSTOM}.kicad_sym", "w").write('(kicad_symbol_lib (version 20251024) (generator "mainboard_gen") (generator_version "10.0")\n' + "\n".join(CUSTOM_SYMS.values()) + "\n)\n")
        # official libraries come from KiCad's global tables; only the project library is listed here
        open(f"{self.outdir}/sym-lib-table", "w").write(f'(sym_lib_table\n  (lib (name "{CUSTOM}")(type "KiCad")(uri "${{KIPRJMOD}}/{CUSTOM}.kicad_sym")(options "")(descr "Project symbols"))\n)\n')
        pro = f"{self.outdir}/{PROJECT}.kicad_pro"
        if not os.path.exists(pro): open(pro, "w").write(json.dumps({"meta": {"filename": f"{PROJECT}.kicad_pro", "version": 3}}, indent=2))
        os.makedirs(f"{self.outdir}/{CUSTOM}.pretty", exist_ok=True)
        for name, text in CUSTOM_FPS.items(): open(f"{self.outdir}/{CUSTOM}.pretty/{name}.kicad_mod", "w").write(text)
        open(f"{self.outdir}/fp-lib-table", "w").write(f'(fp_lib_table\n  (lib (name "{CUSTOM}")(type "KiCad")(uri "${{KIPRJMOD}}/{CUSTOM}.pretty")(options "")(descr "Project footprints"))\n)\n')
        def fp_ok(f):
            lib, name = f.split(":")
            return name in CUSTOM_FPS if lib == CUSTOM else os.path.exists(f"{KICAD_FP}/{lib}.pretty/{name}.kicad_mod")
        self.missing_fp = sorted(f for f in self.fps if not fp_ok(f))
        # every symbol pin number must be a pad of the footprint (catches symbol/footprint numbering mismatches)
        def pads(f):
            lib, name = f.split(":")
            t = CUSTOM_FPS[name] if lib == CUSTOM else open(f"{KICAD_FP}/{lib}.pretty/{name}.kicad_mod").read()
            return set(re.findall(r'\(pad "?([^" ]*)"? ', t)) - {""}
        self.pad_errors = []; cache = {}
        for s in self.sheets:
            for p in s.parts:
                if not p.fp or p.fp in self.missing_fp: continue
                pd = cache.setdefault(p.fp, pads(p.fp)); pins = {q[1] for q in p.sd.pins}
                if pins - pd: self.pad_errors.append(f"{p.ref} {p.sd.lib_id} -> {p.fp}: symbol pins without a pad {sorted(pins - pd)}")
                unused = pd - pins
                if unused and len(self.pad_errors) < 400 and not all(u in ("MP", "SH", "S1", "S2", "S3", "S4") for u in unused):
                    cache.setdefault(("unused", p.fp, p.sd.lib_id), sorted(unused))
        self.unused_pads = {k[1:]: v for k, v in cache.items() if isinstance(k, tuple)}
        json.dump([c for s in self.sheets for c in s.clusters], open(f"{self.outdir}/clusters.json", "w"), indent=0)
        json.dump([dict(ref=p.ref, value=p.value, fp=p.fp, sheet=s.name, lcsc=p.fields.get("LCSC", ""), mpn=p.fields.get("MPN", ""), lib=p.sd.lib_id,
                        pins={q[1]: p.conn[q[1]] for q in p.sd.pins})
                   for s in self.sheets for p in s.parts if not p.ref.startswith("#")], open(f"{self.outdir}/partlist.json", "w"), indent=0)
        single = {n: p for n, p in self.nets.items() if len(p) < 2}
        json.dump(self.nets, open(f"{self.outdir}/netlist.json", "w"), indent=0, sort_keys=True)
        return single
