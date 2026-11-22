"""Graph rules on the design model (registered with app.rules.engine.method). Facts read from the KiCad model are
TOOL-VERIFIED with the verify run's id; voltages and supply points from rules/data carry their own citations."""
import collections
import math
import re

from app.core.evidence import is_vendor
from app.rules import data
from app.rules.engine import Result, method
from app.rules.values import parse_value

GND = "GND"
# two-way series parts on a supply path; jumpers and switches are excluded: their position isn't known from the design
BIDIR_SERIES = re.compile(r"^(L|F|FB)\d")
TVS = re.compile(r"SMBJ|SMCJ|USBLC6|TPD4E|NUP2105|PESD|ESD|BAT54S|TVS", re.I)
DRIVER_TYPES = ("output", "power_out", "bidirectional", "tri_state", "passive", "open_collector", "open_emitter")


def ic(ref):
    return ref.startswith("U")


def d(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def two_nets(m, ref):
    return [p["net"] for p in sorted(m.pins_of(ref), key=lambda p: p["pin"])]


def connected(p):
    return "no_connect" not in p["type"] and not p["net"].startswith("unconnected-")


# --------------------------------------------------------------------------- connectivity

@method("graph:single_pin_net")
def single_pin_net(ctx, rule):
    m, out = ctx.model, []
    for name, n in m.nets.items():
        pins = m.pins_on(name)
        if len(n["nodes"]) == 1 and connected(pins[0]):
            p = pins[0]
            out.append(Result(rule.id, "FAIL", f"net {name} joins only {p['ref']}.{p['pin']} ({p['name'] or 'unnamed'}): "
                              "a label that connects nothing, or a missing wire", refs=[p["ref"]], nets=[name],
                              evidence=[ctx.tool(f"netlist: net {name} has 1 node ({p['ref']}.{p['pin']}, type {p['type']})")],
                              fix="connect the pin, or mark it no-connect if it is meant to be unused"))
    if not out:
        out.append(Result(rule.id, "PASS", f"no single-pin nets among {len(m.nets)} nets (no-connects excluded)",
                          evidence=[ctx.tool(f"netlist: {len(m.nets)} nets checked")]))
    return out


@method("graph:floating_input")
def floating_input(ctx, rule):
    m, out, checked = ctx.model, [], 0
    for p in m.pins:
        if not (p["type"] == "input" and connected(p)):
            continue
        checked += 1
        others = [q for q in m.pins_on(p["net"]) if (q["ref"], q["pin"]) != (p["ref"], p["pin"])]
        if not any(q["type"].split("+")[0] in DRIVER_TYPES for q in others):
            out.append(Result(rule.id, "FAIL", f"{p['ref']}.{p['pin']} ({p['name']}) on {p['net']} has no driver, pull "
                              f"resistor or source: only {len(others)} other input pin(s)", refs=[p["ref"]], nets=[p["net"]],
                              evidence=[ctx.tool(f"netlist: {p['net']} pins " + ", ".join(f"{q['ref']}.{q['pin']}:{q['type']}" for q in others[:8]))],
                              fix="add a pull resistor or connect the driving output"))
    if not out:
        out.append(Result(rule.id, "PASS", f"all {checked} connected input pins have a driver, pull or source on their net",
                          evidence=[ctx.tool(f"netlist: {checked} input pins checked")]))
    return out


# --------------------------------------------------------------------------- power

def gnd_caps(m):
    """net -> [capacitor ref] for capacitors between that net and GND."""
    caps = collections.defaultdict(list)
    for r in m.parts:
        if r.startswith("C"):
            nets = set(two_nets(m, r))
            if GND in nets and len(nets) == 2:
                caps[(nets - {GND}).pop()].append(r)
    return caps


@method("graph:decoupling")
def decoupling(ctx, rule):
    """Each IC power pin gets its own capacitor-to-GND, matched one to one (nearest first). Placement only:
    capacitor values against datasheet recommendations are not checked here."""
    m, out = ctx.model, []
    pass_mm, fail_mm = rule.params.get("pass_mm", 6.0), rule.params.get("fail_mm", 20.0)
    caps = gnd_caps(m)
    pins = [p for p in m.pins if ic(p["ref"]) and p["type"].startswith("power_in") and p["net"] != GND and connected(p)]
    by_ic_net = collections.defaultdict(list)
    for p in pins:
        by_ic_net[(p["ref"], p["net"])].append(p)
    for (ref, net), group in sorted(by_ic_net.items()):
        unplaced = [p for p in group if f"{p['ref']}.{p['pin']}" not in m.pads]
        if unplaced:  # in the schematic but not on the board: distances are meaningless
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{ref} power pin(s) {', '.join(p['pin'] for p in unplaced)} on {net} have no pad "
                              "on the board (schematic/board mismatch?): decoupling not checked", refs=[ref], nets=[net],
                              evidence=[ctx.tool(f"board: no pads for {ref}.{unplaced[0]['pin']}")]))
            group = [p for p in group if p not in unplaced]
        cand = []
        for p in group:
            pad = m.pads[f"{p['ref']}.{p['pin']}"]
            for c in caps.get(net, []):
                cd = min((d(pad, m.pads[f"{c}.{q['pin']}"]) for q in m.pins_of(c) if f"{c}.{q['pin']}" in m.pads), default=None)
                if cd is not None:  # a capacitor without a footprint can't decouple anything
                    cand.append((cd, p["pin"], c))
        taken, best = set(), {}
        for cd, pin, c in sorted(cand):  # greedy one-to-one: each capacitor serves one power pin
            if pin not in best and c not in taken:
                best[pin] = (cd, c)
                taken.add(c)
        for p in group:
            nearest = min((cd for cd, pin, _ in cand if pin == p["pin"]), default=None)
            own = best.get(p["pin"])
            where = f"{ref}.{p['pin']} ({p['name']}) on {net}"
            pad = m.pads.get(f"{p['ref']}.{p['pin']}")
            loc = [{"x": pad["x"], "y": pad["y"], "label": where}] if pad else []
            if nearest is None or nearest > fail_mm:
                out.append(Result(rule.id, "FAIL", f"{where}: no capacitor to GND within {fail_mm:g} mm", refs=[ref], nets=[net],
                                  locations=loc, evidence=[ctx.tool(f"board: nearest cap on {net} " + ("none" if nearest is None else f"{nearest:.1f} mm"))],
                                  fix=f"add a decoupling capacitor at {where}"))
            elif own and own[0] <= pass_mm:
                out.append(Result(rule.id, "PASS", f"{where}: own capacitor {own[1]} at {own[0]:.1f} mm (placement only; value not checked)",
                                  refs=[ref, own[1]], nets=[net],
                                  evidence=[ctx.tool(f"board: {own[1]} pad {own[0]:.2f} mm from {ref}.{p['pin']} pad")]))
            else:
                shared = f"own capacitor {own[1]} at {own[0]:.1f} mm" if own else "no capacitor left for it"
                out.append(Result(rule.id, "NEEDS-REVIEW", f"{where}: {shared} (limit {pass_mm:g} mm); nearest capacitor {nearest:.1f} mm, "
                                  "possibly shared with another pin", refs=[ref] + ([own[1]] if own else []), nets=[net], locations=loc,
                                  evidence=[ctx.tool(f"board: one-to-one match gives {shared}; nearest {nearest:.2f} mm")]))
    for r in out:  # one result per pin: the pin is part of the fingerprint (findings and run-to-run comparison)
        r.detail = {**r.detail, "subject": r.message.split(":")[0][:80]}
    return out


def sources(m):
    """(pin key -> citation) supply entry points from rules/data, plus regulator outputs found in the model."""
    found = {}
    for s in data.load("rails.yaml")["sources"]:
        if "pin" in s:
            found[s["pin"]] = s["cite"]
        else:
            for p in m.pins_on(s["pin_net"]):
                if p["ref"] == s["ref"]:
                    found[f"{p['ref']}.{p['pin']}"] = s["cite"]
    for p in m.pins:
        if p["type"].startswith("power_out") or (ic(p["ref"]) and p["type"].startswith("output") and p["name"] in ("SW", "LX", "PH", "VOUT", "OUT")):
            found.setdefault(f"{p['ref']}.{p['pin']}", None)
    return found


def upstream(m, p):
    """Nets reachable *upstream* from pin p across its part, along a supply path; [] if the part doesn't carry supply.
    Inductors, fuses, ferrites and resistors <= 10 ohm: both ways (jumpers/switches never). FETs: drain <-> source only (never the gate).
    Diodes: cathode -> anode only, and only series diodes (no TVS/zener clamps)."""
    r, part = p["ref"], m.parts[p["ref"]]
    pins = m.pins_of(r)
    if BIDIR_SERIES.match(r) or (r.startswith("R") and (parse_value(part["value"]) or 1e9) <= 10):
        return [q["net"] for q in pins if q["pin"] != p["pin"]]
    if r.startswith("Q") and p["name"] in ("D", "S"):
        return [q["net"] for q in pins if q["name"] in ("D", "S") and q["net"] != p["net"]]
    if r.startswith("D") and p["name"] == "K" and not (TVS.search(part["value"]) or re.search(r"BZT|ZENER", part["value"], re.I)):
        return [q["net"] for q in pins if q["name"] == "A"]
    return []


def trace_to_source(m, net, srcs):
    """BFS upstream from a rail to a source pin. Returns (source pin, path) or None."""
    seen, queue = {net}, collections.deque([(net, [net])])
    while queue:
        n, path = queue.popleft()
        for p in m.pins_on(n):
            key = f"{p['ref']}.{p['pin']}"
            if key in srcs:
                return key, path
            for other in upstream(m, p):
                if other not in seen and other != GND and not other.startswith("unconnected-"):
                    seen.add(other)
                    queue.append((other, path + [p["ref"], other]))
    return None


@method("graph:rail_source")
def rail_source(ctx, rule):
    m, out = ctx.model, []
    srcs = sources(m)
    rails = [n for n, v in m.nets.items() if n != GND and (v["cls"] == "Power" or data.rail_voltage(n)) and len(v["nodes"]) >= 2]
    for net in sorted(rails):
        hit = trace_to_source(m, net, srcs)
        if hit:
            key, path = hit
            ev = [ctx.tool(f"netlist path {' -> '.join(path)} -> {key}")]
            if srcs[key]:
                ev.append(data.citation(srcs[key]))
            out.append(Result(rule.id, "PASS", f"{net} is fed from {key} via {' -> '.join(path[1:]) or 'direct'}", nets=[net], evidence=ev))
        else:
            out.append(Result(rule.id, "FAIL", f"{net}: no supply source found (no regulator output, supply connector or listed "
                              "module output reachable through series parts)", nets=[net],
                              evidence=[ctx.tool(f"netlist: {net} ({len(m.nets[net]['nodes'])} pins) traced, no source")],
                              fix=f"check how {net} is meant to be powered: a renamed label or a missing link is likely"))
    return out


# --------------------------------------------------------------------------- protection and polarity

MODULE_SOCKETS = {"J57", "J58"}


@method("graph:esd_on_connectors")
def esd_on_connectors(ctx, rule):
    m, out = ctx.model, []
    for ref in sorted((r for r in m.parts if re.match(r"^J\d", r) and r not in MODULE_SOCKETS), key=lambda r: int(r[1:])):
        sig = sorted({p["net"] for p in m.pins_of(ref) if connected(p) and p["net"] != GND and not (
            m.nets[p["net"]]["cls"] in ("Power", "HighCurrent", "Analog,HighCurrent") or data.rail_voltage(p["net"]))})
        if not sig:
            continue
        bare = [n for n in sig if not any(TVS.search(m.parts[q["ref"]]["value"]) for q in m.pins_on(n) if q["ref"] != ref)]
        if bare:
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{ref} ({m.parts[ref]['value']}): {len(bare)} of {len(sig)} signal nets have no "
                              f"TVS/ESD part on the net: {', '.join(bare[:6])}{'…' if len(bare) > 6 else ''}", refs=[ref], nets=bare[:10],
                              evidence=[ctx.tool(f"netlist: no TVS/ESD-type part on {', '.join(bare[:6])}")],
                              fix="decide whether these lines leave the enclosure; if so add ESD protection"))
        else:
            out.append(Result(rule.id, "PASS", f"{ref} ({m.parts[ref]['value']}): all {len(sig)} signal nets have a TVS/ESD part",
                              refs=[ref], nets=sig[:10], evidence=[ctx.tool(f"netlist: protection found on {', '.join(sig[:6])}")]))
    return out


def vmax(net):
    v = data.rail_voltage(net)
    return None if v is None else (v[1] if net != GND else 0.0)


def volt(net):
    return 0.0 if net == GND else vmax(net)


@method("graph:polarity")
def polarity(ctx, rule):
    m, out = ctx.model, []
    for r, part in sorted(m.parts.items()):
        pins = {p["pin"]: p for p in m.pins_of(r)}
        if r.startswith("C") and "CP_" in part["footprint"]:
            plus, minus = pins["1"]["net"], pins["2"]["net"]  # Device:C_Polarized pin 1 = +
            a, b = volt(plus), volt(minus)
            if a is None or b is None:
                continue
            ok = a >= b
            out.append(Result(rule.id, "PASS" if ok else "FAIL", f"{r} ({part['value']}): + on {plus} ({a:g} V), - on {minus} ({b:g} V)",
                              refs=[r], nets=[plus, minus], evidence=[ctx.tool(f"netlist: {r} pin1(+)={plus}, pin2(-)={minus}")],
                              fix=None if ok else f"rotate {r}: its + terminal is on the lower-voltage net"))
        elif r.startswith("D") and len(pins) == 2 and {p["name"] for p in pins.values()} == {"A", "K"}:
            an = next(p["net"] for p in pins.values() if p["name"] == "A")
            kn = next(p["net"] for p in pins.values() if p["name"] == "K")
            a, k = volt(an), volt(kn)
            if a is None or k is None or a == k:
                continue  # signal side, or both on equal rails: direction not decidable from voltages
            tvs = bool(TVS.search(part["value"]) or re.search(r"BZT|ZENER", part["value"], re.I))
            # series diode (OR-ing, reverse block): anode on the higher rail; clamp/zener/TVS to GND: cathode higher
            kind = "clamp" if tvs or an == GND else "series"
            ok = (k > a) if kind == "clamp" else (a >= k)
            out.append(Result(rule.id, "PASS" if ok else "FAIL",
                              f"{r} ({part['value']}, {kind}): anode {an} ({a:g} V), cathode {kn} ({k:g} V)", refs=[r], nets=[an, kn],
                              evidence=[ctx.tool(f"netlist: {r} A={an}, K={kn}")],
                              fix=None if ok else f"check {r}'s orientation for a {kind} diode"))
    return out


# --------------------------------------------------------------------------- pulls

CONTROL_PIN = re.compile(r"^/?(N?RST|N?RESET|BOOT0?|N?EN|ENN|DRV_EN|OE|nRPIBOOT|PMIC_ENABLE|EN/UVLO|UVEN)$", re.I)
I2C_NET = re.compile(r"(^|_)(SDA|SCL)$")


def is_supply(m, net):
    """A rail by voltage table or name, a Power-class net, or a net feeding an IC power pin (e.g. BRK_12V)."""
    if net == GND:
        return False
    return (m.nets.get(net, {}).get("cls") == "Power" or data.rail_voltage(net) is not None
            or any(ic(p["ref"]) and p["type"].startswith("power_in") for p in m.pins_on(net)))


def pulls(m, net, max_hops=3):
    """[(chain, value of first resistor, 'up'|'down', end net)]: resistor paths (<= max_hops resistors, e.g. a
    UV/OV divider) from this net to a supply (pull-up) or GND (pull-down)."""
    out, seen = [], {net}
    frontier = [(net, [])]
    for _ in range(max_hops):
        nxt = []
        for n, chain in frontier:
            for p in m.pins_on(n):
                r = p["ref"]
                if not r.startswith("R") or r in chain:
                    continue
                others = [q["net"] for q in m.pins_of(r) if q["pin"] != p["pin"]]
                if len(others) != 1:
                    continue
                o, c = others[0], chain + [r]
                if o == GND:
                    out.append((c, m.parts[c[0]]["value"], "down", o))
                elif is_supply(m, o):
                    out.append((c, m.parts[c[0]]["value"], "up", o))
                elif o not in seen:
                    seen.add(o)
                    nxt.append((o, c))
        frontier = nxt
    return out


def logic_driver(m, net):
    """A push-pull output on this net from dedicated logic (not the MCU or a module socket, whose pins float in reset)."""
    for p in m.pins_on(net):
        if ic(p["ref"]) and p["type"].split("+")[0] == "output" and p["ref"] != "U11":
            return p
    return None


def internal_pulls(m, net):
    hits = []
    for e in data.load("pullups.yaml")["internal"]:
        ref, pin = e["pin"].split(".")
        if any(p["ref"] == ref and p["pin"] == pin for p in m.pins_on(net)):
            hits.append(e)
    return hits


@method("graph:pull_resistors")
def pull_resistors(ctx, rule):
    m, out, targets = ctx.model, [], {}
    for p in m.pins:
        if not connected(p) or p["net"] == GND or data.rail_voltage(p["net"]) or m.nets[p["net"]]["cls"] == "Power":
            continue
        why = ("open-collector output" if p["type"].startswith("open_collector") else
               "reset/boot/enable input" if p["type"].startswith("input") and CONTROL_PIN.match(p["name"] or "") else None)
        if why:
            targets.setdefault(p["net"], []).append(f"{p['ref']}.{p['pin']} {p['name']} ({why})")
    for n in m.nets:
        if I2C_NET.search(n) and len(m.nets[n]["nodes"]) >= 2:
            targets.setdefault(n, []).append("I2C line")
    for net, why in sorted(targets.items()):
        ext, inner = pulls(m, net), internal_pulls(m, net)
        refs = sorted({w.split(".")[0] for w in why if "." in w})
        drv = None if ext or inner or "I2C line" in why else logic_driver(m, net)
        if drv:
            out.append(Result(rule.id, "PASS", f"{net} ({'; '.join(why[:3])}): driven by {drv['ref']}.{drv['pin']} "
                              f"({m.parts[drv['ref']]['value']} push-pull output)", refs=refs + [drv["ref"]], nets=[net],
                              evidence=[ctx.tool(f"netlist: {net} driven by {drv['ref']}.{drv['pin']} type {drv['type']}")]))
            continue
        if ext or inner:
            desc = ", ".join(f"{'-'.join(c)} {v} pull-{d} to {o}" for c, v, d, o in ext) or "internal only"
            ev = [ctx.tool(f"netlist: {net}: {desc}")] + [data.citation(e["cite"]) for e in inner]
            msg = f"{net} ({'; '.join(why[:3])}): " + "; ".join(filter(None, [
                ", ".join(f"{'-'.join(c)} pull-{d} to {o}" for c, v, d, o in ext),
                ", ".join(f"internal {e['value']} pull-{e['direction']} in {e['pin']}" for e in inner)]))
            out.append(Result(rule.id, "PASS", msg, refs=refs + sorted({c[0] for c, *_ in ext}), nets=[net], evidence=ev,
                              detail={"pulls": [{"chain": c, "value": v, "dir": d, "to": o} for c, v, d, o in ext]}))
        else:
            out.append(Result(rule.id, "FAIL", f"{net} ({'; '.join(why[:3])}): no pull resistor on the board and no cited internal pull",
                              refs=refs, nets=[net], evidence=[ctx.tool(f"netlist: no resistor from {net} to a rail or GND")],
                              fix=f"add a pull-up/down on {net}, or cite the internal pull in rules/data/pullups.yaml"))
    return out


# --------------------------------------------------------------------------- supply limits and domains

NAME_RAIL_TOL = 0.10  # a rail known only by its net name: nominal ±10 % (an estimate) until Phase 3 computes real ranges


@method("graph:power_pin_rail")
def power_pin_rail(ctx, rule):
    """Each IC power pin: the rail's maximum (cited) against the part's recommended operating range (cited).
    Below min_margin of headroom the result is NEEDS-REVIEW even when the limit is met."""
    m, out = ctx.model, []
    min_margin = rule.params.get("min_margin", 0.10)
    seen = set()
    for p in m.pins:
        if not (ic(p["ref"]) and p["type"].startswith("power_in") and connected(p) and p["net"] != GND):
            continue
        key = (p["ref"], p["name"], p["net"])
        if key in seen:
            continue
        seen.add(key)
        value, where = m.parts[p["ref"]]["value"], f"{p['ref']}.{p['pin']} {p['name']} ({m.parts[p['ref']]['value']})"
        rail, limits = data.rail_voltage(p["net"]), data.part_limits(value)
        lim = next(((pins[p["name"]], c) for pins, c in limits if p["name"] in pins), None)
        if rail is None or lim is None:
            missing = "rail voltage unknown" if rail is None else ("part not in the supply table" if not limits else f"pin {p['name']} not in the supply table")
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{where} on {p['net']}: {missing}", refs=[p["ref"]], nets=[p["net"]],
                              evidence=[ctx.tool(f"netlist: {p['ref']}.{p['pin']} power_in on {p['net']}")]))
            continue
        (rmin, rmax, rcite), (pl, pcite) = rail, lim
        est, nominal, reg_cites = [], None, []
        if rcite is None:  # a regulated rail: the regulator's worst case (Phase 3) replaces the net-name estimate
            from app.rules.calc import rail_range
            rr = rail_range(m, p["net"])
            if rr:
                rmin, rmax, reg_cites, est = rr[0], rr[1], rr[2], list(rr[3])
        if rcite is None and not reg_cites:  # rail voltage from the net name only: nominal +-10 % (an estimate)
            nominal, rmin, rmax = rmin, rmin * (1 - NAME_RAIL_TOL), rmax * (1 + NAME_RAIL_TOL)
            est.append(f"ESTIMATE: {p['net']} = {nominal:g} V nominal ±{NAME_RAIL_TOL:.0%} (from the net name; real range in Phase 3)")
        margin = min((pl["max"] - rmax) / pl["max"], (rmin - pl["min"]) / rmin)
        ev = [ctx.tool(f"netlist: {p['ref']}.{p['pin']} on {p['net']}"), data.citation(pcite)] + ([data.citation(rcite)] if rcite else [])
        ev += [data.citation(c) for c in reg_cites]
        note = rcite and not is_vendor(rcite["file"])
        src = "design note" if note else "cited" if rcite else "regulator worst case" if reg_cites else "net name ±10 % estimate"
        msg = (f"{where} on {p['net']}: rail {rmin:g}–{rmax:g} V ({src}) vs recommended {pl['min']:g}–{pl['max']:g} V; "
               f"margin {margin:.1%}")
        if nominal is not None and not pl["min"] <= nominal <= pl["max"]:
            status = "FAIL"  # even the nominal voltage is outside the range
        elif rmax > pl["max"] or rmin < pl["min"]:
            status = "NEEDS-REVIEW" if nominal is not None else "FAIL"  # only the estimated tolerance band crosses the limit
            msg += " (the estimated ±10 % band crosses the limit)" if nominal is not None else ""
        elif margin < min_margin:
            status, msg = "NEEDS-REVIEW", msg + f" (below the {min_margin:.0%} review threshold)"
        else:
            status = "PASS"
        out.append(Result(rule.id, status, msg, refs=[p["ref"]], nets=[p["net"]], evidence=ev, margin=round(margin, 4), estimates=est,
                          detail={"design_note_basis": [f"{p['net']} {rmin:g}–{rmax:g} V: {rcite['excerpt'][:80]}"]} if note else {},
                          fix=None if status == "PASS" else f"check {where}'s supply against its datasheet limit"))
    for r in out:  # one result per pin: the pin is part of the fingerprint (findings and run-to-run comparison)
        r.detail = {**r.detail, "subject": r.message.split(":")[0][:80]}
    return out


IO_SUPPLY = re.compile(r"^(VIO|VCC_IO|VCCIO|VDDIO|VDD_IO|VCCI)$", re.I)


def ic_rails(m, ref):
    return {p["net"] for p in m.pins_of(ref) if p["type"].startswith("power_in") and p["net"] != GND}


@method("graph:voltage_domain")
def voltage_domain(ctx, rule):
    """Signal nets joining ICs on different logic supply rails. Tolerance needs datasheet input levels (Phase 4):
    such nets are NEEDS-REVIEW here, never PASS by assumption."""
    m, out, same = ctx.model, [], 0
    for name, n in m.nets.items():
        if name == GND or is_supply(m, name) or len(n["nodes"]) < 2:
            continue
        ics = sorted({r for r, _ in n["nodes"] if ic(r)})
        if len(ics) < 2:
            continue
        doms = {}
        for r in ics:
            io = [p["net"] for p in m.pins_of(r) if p["type"].startswith("power_in") and IO_SUPPLY.match(p["name"] or "")]
            vs = {data.rail_voltage(x)[1] for x in (io or ic_rails(m, r)) if data.rail_voltage(x) and data.rail_voltage(x)[1] <= 5.5}
            if vs:
                doms[r] = max(vs)  # logic level: the part's I/O supply pin if it has one, else its highest logic supply
        if len(set(doms.values())) > 1:
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{name} joins parts on different logic supplies: " +
                              ", ".join(f"{r} {v:g} V" for r, v in sorted(doms.items())), refs=sorted(doms), nets=[name],
                              evidence=[ctx.tool(f"netlist: {name} joins {', '.join(sorted(doms))}")],
                              fix="confirm each receiver's input is tolerant of the driver's level (Phase 4 checks VOH/VIH)"))
        else:
            same += 1
    out.append(Result(rule.id, "PASS", f"{same} multi-IC signal nets join parts on the same logic supply",
                      evidence=[ctx.tool(f"netlist: {same} nets checked")]))
    return out


@method("erc")
def erc_attention(ctx, rule):
    """The latest ERC run's needs-attention items (classified in app/kicad_runs.py)."""
    sm = ctx.erc
    if not sm or "all_checks" not in sm:
        return [Result(rule.id, "BLOCKED", "no classified ERC run available", fix="run ERC first")]
    ev = [__import__("app.core.evidence", fromlist=["Evidence"]).Evidence(label="TOOL-VERIFIED", tool="erc", run_id=sm["run_id"],
                                                                          excerpt=f"ERC all checks: {sm['needs_attention']} need attention of {sm['total']}")]
    out = []
    for g, x in sm["all_checks"].items():
        if not (isinstance(x, dict) and "by_type" in x):
            continue
        for t, d in x["by_type"].items():
            if d["attention"]:
                out.append(Result(rule.id, "FAIL" if d["severity"] == "error" else "NEEDS-REVIEW",
                                  f"ERC {t}: {d['attention']} item(s) need attention ({d['reason']}); e.g. {d['examples'][0] if d['examples'] else ''}",
                                  evidence=ev))
    return out or [Result(rule.id, "PASS", f"ERC: no items need attention ({sm['total']} reported, all classified benign)", evidence=ev)]
