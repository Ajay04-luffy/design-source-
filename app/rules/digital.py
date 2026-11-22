"""Digital interface rules pulled forward from Phase 4 (minimal): UART crossing, I2C addresses, I2C pull-up rise time."""
import re

from app.rules import conditions, data
from app.rules.engine import Result, method
from app.rules.graph import GND, pulls
from app.rules.values import parse_value

TX_NAME = re.compile(r"(^|_)TXD?(_|$)")
RX_NAME = re.compile(r"(^|_)RXD?(_|$)")


def far_nets(m, net, hops=2):
    """Nets reached from `net` through series resistors (up to `hops`), excluding rails/GND."""
    seen, frontier = [net], [net]
    for _ in range(hops):
        nxt = []
        for n in frontier:
            for p in m.pins_on(n):
                if p["ref"].startswith("R"):
                    for q in m.pins_of(p["ref"]):
                        o = q["net"]
                        if o not in seen and o != GND and not data.rail_voltage(o):
                            seen.append(o)
                            nxt.append(o)
        frontier = nxt
    return seen


@method("digital:uart_crossing")
def uart_crossing(ctx, rule):
    """MCU UART pin (role cited from CubeMX) -> through series resistors -> the far end's role from the designer's net
    name (e.g. CM5_RXD). TX must meet RX. Links ending at an external connector depend on the cable: NEEDS-REVIEW."""
    m, out = ctx.model, []
    mcu = {p["name"]: p for p in m.pins_of("U11")}
    for e in data.load("digital.yaml")["uart_mcu_pins"]:
        p = mcu.get(e["pin"])
        if not p:
            continue
        nets = far_nets(m, p["net"])
        ends = [q for n in nets for q in m.pins_on(n) if q["ref"] != "U11" and not q["ref"].startswith(("R", "TP", "C"))]
        far = [n for n in nets[1:]] or [p["net"]]
        roles = {("TX" if TX_NAME.search(n) else "RX" if RX_NAME.search(n) else None) for n in far if "MCU" not in n}
        roles.discard(None)
        ev = [ctx.tool(f"netlist: U11.{p['pin']} ({e['pin']}) on {p['net']} -> {' -> '.join(nets[1:]) or '(direct)'}; ends "
                       + ", ".join(f"{q['ref']}.{q['pin']} {q['name']}" for q in ends[:4])), data.citation(e["cite"])]
        where = f"U11 {e['pin']} ({e['signal']}) on {p['net']}"
        module = [q for q in ends if q["ref"] in ("J57", "J58")]
        if not module:
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{where} ends at {', '.join(sorted({q['ref'] for q in ends})) or 'nothing'}: "
                              "an external connector, so the crossing depends on the cable or device convention",
                              refs=["U11"] + sorted({q["ref"] for q in ends}), nets=[p["net"]], evidence=ev))
            continue
        want = "RX" if e["role"] == "TX" else "TX"
        if roles == {want}:
            pins = ", ".join(f"{q['ref']}.{q['pin']} {q['name']}" for q in module)
            out.append(Result(rule.id, "PASS", f"{where}: {e['role']} meets the module's {want} ({', '.join(far)}, {pins})",
                              refs=["U11"] + [q["ref"] for q in module], nets=[p["net"]] + far, evidence=ev))
        elif roles:
            out.append(Result(rule.id, "FAIL", f"{where}: {e['role']} is wired to the module's {'/'.join(sorted(roles))} "
                              f"({', '.join(far)}): TX must meet RX", refs=["U11"] + [q["ref"] for q in module],
                              nets=[p["net"]] + far, evidence=ev, fix="swap the TX/RX labels at one end"))
        else:
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{where}: far-end role not stated by a net name ({', '.join(far)})",
                              refs=["U11"], nets=[p["net"]], evidence=ev))
    return out


def i2c_buses(m):
    """[(sda net, scl net)] pairs on the board (names ending SDA/SCL with the same prefix)."""
    out = []
    for n in m.nets:
        if n.endswith("SDA") and len(m.nets[n]["nodes"]) >= 2:
            scl = n[:-3] + "SCL"
            if scl in m.nets:
                out.append((n, scl))
    return out


@method("digital:i2c_address")
def i2c_address(ctx, rule):
    m, out = ctx.model, []
    devs = data.load("digital.yaml")["i2c_devices"]
    for sda, scl in sorted(i2c_buses(m)):
        known, unknown, ev = {}, [], [ctx.tool(f"netlist: I2C bus {sda}/{scl}")]
        for p in m.pins_on(sda):
            part = m.parts[p["ref"]]
            if p["ref"].startswith(("R", "C", "TP", "D")):
                continue
            d = next((x for x in devs if x["match"] in part["value"]), None)
            if not d:
                unknown.append(p["ref"])
                continue
            addr = d["base"]
            straps = []
            for pin, bit in d["straps"].items():
                net = next((q["net"] for q in m.pins_of(p["ref"]) if q["pin"] == pin), None)
                level = 0 if net == GND else 1 if (net and data.rail_voltage(net)) else None
                straps.append(f"pin {pin}={net}")
                if level is None:
                    addr = None
                    break
                addr |= level << bit
            known.setdefault(addr, []).append(p["ref"])
            for c in (d["cite"], d["straps_cite"]):
                if data.citation(c) not in ev:
                    ev.append(data.citation(c))
        clash = {a: r for a, r in known.items() if a is not None and len(r) > 1}
        undecided = known.get(None, [])
        desc = ", ".join(f"{','.join(r)}=0x{a:02X}" for a, r in sorted((a, r) for a, r in known.items() if a is not None))
        if clash:
            out.append(Result(rule.id, "FAIL", f"I2C {sda}: address clash " + "; ".join(f"0x{a:02X} used by {', '.join(r)}" for a, r in clash.items()),
                              refs=[r for rs in clash.values() for r in rs], nets=[sda, scl], evidence=ev,
                              fix="re-strap one device's address pins"))
        elif known and not undecided:
            out.append(Result(rule.id, "PASS" if not unknown else "NEEDS-REVIEW",
                              f"I2C {sda}: {desc}; no clash among known devices"
                              + (f"; devices without address data: {', '.join(unknown)}" if unknown else ""),
                              refs=[r for rs in known.values() for r in rs] + unknown, nets=[sda, scl], evidence=ev))
        elif known or unknown:
            out.append(Result(rule.id, "NEEDS-REVIEW", f"I2C {sda}: addresses not determinable ({', '.join(undecided + unknown)})",
                              refs=undecided + unknown, nets=[sda, scl], evidence=ev))
    return out


@method("digital:i2c_pullup")
def i2c_pullup(ctx, rule):
    """Rise time 0.8473 x R x C_bus against the mode limit. C_bus = cited pin capacitances + estimates (trace length,
    pins without data). Worst case R (tolerance). Estimates are named; the engine needs a 30 % margin to pass."""
    m, out = ctx.model, []
    dd = data.load("digital.yaml")
    a = dd["i2c_assumptions"]
    limit = a["rise_time_ns"][a["mode"]]
    from app.rules.calc import r_tol
    for sda, scl in sorted(i2c_buses(m)):
        for line in (sda, scl):
            ups = [c for c in pulls(m, line, max_hops=1) if c[2] == "up"]
            if not ups:
                continue  # no on-board pull-up (internal pulls are pull_resistors' business)
            est = [f"ESTIMATE: I2C {a['mode']}-mode rise-time limit {limit} ns (I2C specification, not in the repo)",
                   f"ESTIMATE: bus speed assumed {a['mode']}-mode (set in firmware)"]
            rs = [parse_value(m.parts[c[0][0]]["value"]) * (1 + r_tol(m, c[0][0], est)) for c in ups]
            r = 1 / sum(1 / x for x in rs)  # parallel pull-ups
            cpf, ev, conds = 0.0, [ctx.tool(f"netlist: {line} pull-up {', '.join(c[0][0] + ' ' + m.parts[c[0][0]]['value'] for c in ups)}")], []
            for p in m.pins_on(line):
                if p["ref"].startswith(("R", "TP")):
                    continue
                cap = next((x for x in dd["pin_capacitance_pf"] if x["match"] in m.parts[p["ref"]]["value"]), None)
                if cap:
                    cpf += cap["pf"]
                    conds += [dict(c, text=f"{p['ref']} {c['text']}") for c in conditions.evaluate(m, p["ref"], cap["cite"].get("conditions"))]
                    if data.citation(cap["cite"]) not in ev:
                        ev.append(data.citation(cap["cite"]))
                else:
                    cpf += a["unknown_pin_pf"]
                    est.append(f"ESTIMATE: {p['ref']}.{p['pin']} capacitance {a['unknown_pin_pf']} pF (no cited value)")
            length = sum(((t["x2"] - t["x1"]) ** 2 + (t["y2"] - t["y1"]) ** 2) ** 0.5 for t in m.tracks if t["net"] == line)
            cpf += length * a["trace_pf_per_mm"]
            est.append(f"ESTIMATE: trace {length:.0f} mm x {a['trace_pf_per_mm']} pF/mm")
            tr = 0.8473 * r * cpf * 1e-12 * 1e9
            mg = (limit - tr) / limit
            out.append(Result(rule.id, "PASS" if tr <= limit else "FAIL",
                              f"{line}: rise time {tr:.0f} ns (R {r/1e3:.2f} k worst case, C {cpf:.0f} pF) vs {limit} ns; margin {mg:.0%}",
                              refs=[c[0][0] for c in ups], nets=[line], evidence=ev, estimates=est, margin=round(mg, 4),
                              detail={"rise_ns": round(tr, 1), "r_ohm": round(r), "c_pf": round(cpf, 1), "trace_mm": round(length, 1),
                                      "conditions": conds,
                                      # the 300 ns limit is the I2C specification, which is not in docs/ yet
                                      "uncited_requirement": [f"I2C {a['mode']}-mode rise time {limit} ns (NXP UM10204 not in docs/)"]},
                              fix=None if tr <= limit else f"lower the pull-up on {line} (rise time {tr:.0f} ns > {limit} ns)"))
    return out
