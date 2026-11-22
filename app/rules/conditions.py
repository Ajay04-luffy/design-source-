"""Datasheet test conditions of cited values. A cite may list conditions:
    conditions:
      - {text: "VPROG = 4 V", kind: divider, ref_pin: PROG, from_pin: VREF, from_v: [3.9, 4.1], min: 3.9, max: 4.1}
      - {text: "Vcc = 5.0V", kind: supply, ref_pin: VCC, min: 4.75, max: 5.25}
      - {text: "TA = 25°C", kind: fixed}                 # a test point the netlist can't show: unverified
      - {text: "TJ = –40°C to 150°C", kind: range}       # validity over the rated range: recorded, not blocking
Each becomes {text, status: met | not met | unverified | range, design}. The engine keeps a result with an open
(not met / unverified) condition out of PASS. `text` must appear on the cited page (tests/test_rule_data.py)."""
from app.core.evidence import is_vendor
from app.rules import data
from app.rules.graph import GND
from app.rules.values import parse_value


def _pin_net(m, ref, name):
    return next((p["net"] for p in m.pins_of(ref) if p["name"] == name), None)


def _between(m, a, b):
    return [p["ref"] for p in m.pins_on(a) if p["ref"].startswith("R")
            and [q["net"] for q in m.pins_of(p["ref"]) if q["pin"] != p["pin"]] == [b]]


def divider(m, ref, pin, from_pin):
    """(ratio, Rtop+Rbot) of the divider feeding `pin` from `from_pin` of the same part, or None."""
    n, src = _pin_net(m, ref, pin), _pin_net(m, ref, from_pin)
    top, bot = _between(m, n or "", src or ""), _between(m, n or "", GND)
    if len(top) != 1 or len(bot) != 1:
        return None
    rt, rb = parse_value(m.parts[top[0]]["value"]), parse_value(m.parts[bot[0]]["value"])
    return rb / (rt + rb), rt + rb, top[0], bot[0]


def evaluate(m, ref, conds):
    out = []
    for c in conds or []:
        status, design = "unverified", None
        if c["kind"] == "range":
            status = "range"
        elif c["kind"] == "supply":
            net = _pin_net(m, ref, c["ref_pin"]) or ""
            rv = data.rail_voltage(net)
            if rv and rv[2] and not is_vendor(rv[2]["file"]):  # a design-note range can't confirm a condition: net name only
                v = data.NAMED.match(net)
                rv = (float(f"{v.group(1)}.{v.group(2) or 0}"),) * 2 + (None,) if v else None
            if rv:
                design = f"{ref}.{c['ref_pin']} on {net} ({rv[0]:g}–{rv[1]:g} V{', from the net name' if rv[2] is None else ''})"
                status = "met" if c["min"] <= rv[0] and rv[1] <= c["max"] else "not met"
        elif c["kind"] in ("divider", "divider_current"):
            d = divider(m, ref, c["ref_pin"], c["from_pin"])
            if d:
                ratio, rsum, top, bot = d
                lo, hi = c["from_v"]
                if c["kind"] == "divider":
                    v = (lo * ratio, hi * ratio)
                    design = f"{ref}.{c['ref_pin']} = {v[0]:.2f}–{v[1]:.2f} V ({top}/{bot} from {c['from_pin']})"
                else:
                    v = (lo / rsum, hi / rsum)
                    design = f"{ref}.{c['from_pin']} load {v[1] * 1e6:.0f} µA ({top} + {bot})"
                status = "met" if c["min"] <= v[0] and v[1] <= c["max"] else "not met"
        out.append({"text": c["text"], "status": status, **({"design": design} if design else {})})
    return out
