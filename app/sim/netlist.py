"""Extract a SPICE subcircuit around chosen parts from the design model (app.ingest.model.build_model).
Passives come from their netlist values; semiconductors and ICs through app/sim/model_map.yaml (vendor or behavioral,
never silently faked). Every net that also reaches a part outside the selection is a boundary: the scenario must bind
it (a source, a load or "open"), or extraction is refused naming the unbound nets."""
import random
import re

from app.rules import data
from app.rules.graph import GND
from app.rules.values import parse_value
from app.sim import models

PASSIVE = {"R": "R", "C": "C", "L": "L"}
DEFAULT_TOL = {"R": 0.01, "C": 0.10, "L": 0.20}  # used only when the value text prints no %, and then named as an ESTIMATE
DCBIAS_LOSS = 0.8   # MLCC capacitance lost per unit of V/Vrated (no capacitor datasheet in the package: an ESTIMATE)
DCBIAS_FLOOR = 0.2  # never below 20 % of nominal


def dc_bias(m, ref, part, pins):
    """(retained fraction, note) for a ceramic SMD capacitor under its DC bias; (1.0, None) when not applicable."""
    if not part["footprint"].startswith("Capacitor_SMD:C_"):  # electrolytics / polymer: no DC-bias loss modelled
        return 1.0, None
    nets = {p["net"] for p in pins} - {GND}
    rated = re.search(r"(\d+(?:\.\d+)?)\s*V\b", part["value"])
    named = [data.NAMED.match(n) for n in nets]
    if len(nets) != 1 or not rated or not named[0]:
        return 1.0, f"ESTIMATE: {ref} DC bias or rating unknown: no DC-bias derating applied"
    v = float(f"{named[0].group(1)}.{named[0].group(2) or 0}")
    keep = max(DCBIAS_FLOOR, 1 - DCBIAS_LOSS * v / float(rated.group(1)))
    return keep, (f"ESTIMATE: MLCC DC-bias derating {DCBIAS_LOSS:.0%} x V/Vrated (no capacitor datasheet in the package)"
                  if keep < 1 else None)


class Unbound(ValueError):
    pass


def node(net):
    """SPICE-safe node name; GND is node 0."""
    if net == GND:
        return "0"
    return "N_" + re.sub(r"[^A-Za-z0-9_]", lambda m: {"+": "P", "-": "M", ".": "_"}.get(m.group(), "_"), net)


def binding_line(i, net, b):
    """'V 24' | 'V PWL(0 0 1m 24)' | 'R 6' | 'I 2' | 'C 10u' | 'open' -> a SPICE element from the net to ground."""
    kind, _, val = b.strip().partition(" ")
    kind = kind.upper()
    if kind == "OPEN":
        return None
    if kind not in ("V", "R", "I", "C"):
        raise ValueError(f"binding for {net} must be V, R, I, C or open: {b!r}")
    return f"{kind}B{i} {node(net)} 0 {val}"


def tolerance(letter, value_text):
    t = re.search(r"(\d+(?:\.\d+)?)\s*%", value_text or "")
    return (float(t.group(1)) / 100, None) if t else (DEFAULT_TOL[letter], f"ESTIMATE: {letter} tolerance ±{DEFAULT_TOL[letter]:.0%} where the value prints none")


def extract(m, refs, bindings=None, seed=None, session=None, overrides=None, derate=True):
    """-> {"netlist": text (no analysis), "files": {name: text}, "models": [model ids], "nodes": {net: node},
    "sources": {net: binding source name}, "estimates": [...]}. With a seed, every passive is drawn uniformly
    within its tolerance (Monte Carlo); the draw is reproducible from the seed."""
    bindings = dict(bindings or {})
    rng, est = (random.Random(seed) if seed is not None else None), []
    refs = list(dict.fromkeys(refs))
    missing = [r for r in refs if r not in m.parts]
    if missing:
        raise ValueError(f"unknown parts: {', '.join(missing)}")
    lines, files, used, nets = [], {}, [], set()
    for ref in refs:
        part, pins = m.parts[ref], m.pins_of(ref)
        nets |= {p["net"] for p in pins}
        letter = re.match(r"[A-Z]+", ref).group()
        if letter in PASSIVE:
            if len(pins) != 2:
                raise ValueError(f"{ref}: a two-pin {letter} expected, it has {len(pins)} pins")
            v = parse_value(part["value"])
            if v is None:
                raise ValueError(f"{ref}: value {part['value']!r} is not a plain {letter} value")
            if letter == "C" and derate:
                keep, note = dc_bias(m, ref, part, pins)
                v *= keep
                if note and note not in est:
                    est.append(note)
            if rng:
                tol, note = tolerance(letter, part["value"])
                v *= 1 + tol * rng.uniform(-1, 1)
                if note and note not in est:
                    est.append(note)
            lines.append(f"{PASSIVE[letter]}{ref} {node(pins[0]['net'])} {node(pins[1]['net'])} {v:g}")
            continue
        mid = (overrides or {}).get(ref) or models.for_part(part["value"], session)  # else the highest-priority validated model
        if mid is None:
            raise ValueError(f"{ref} ({part['value']}): no model in app/sim/model_map.yaml: add a vendor or behavioral model")
        spec = models.model_map()[mid]
        text, why = models.model_text(mid)
        if text is None:
            raise ValueError(f"{ref}: {why}")
        by_name = {}
        for p in pins:
            by_name.setdefault(p["name"], p["net"])
        by_num = {p["pin"]: p["net"] for p in pins}
        order = spec.get("pins")
        if not order:
            raise ValueError(f"{ref}: model {mid} has no pin map")
        conn = []
        for sub_pin, key in order.items():  # subckt pin -> KiCad pin number or name
            net = by_num.get(str(key)) or by_name.get(str(key))
            if net is None:
                raise ValueError(f"{ref}: pin {key} for {mid}.{sub_pin} not in the netlist")
            conn.append(node(net))
        lines.append(f"X{ref} {' '.join(conn)} {spec['subckt']}" + (f" PARAMS: {spec['params_line']}" if spec.get("params_line") else ""))
        if mid not in used:
            used.append(mid)
            files[f"{mid}.lib"] = text
    inside = set(refs)
    boundary = sorted(n for n in nets if n != GND and any(p["ref"] not in inside for p in m.pins_on(n)))
    unbound = [n for n in boundary if n not in bindings]
    if unbound:
        raise Unbound(f"boundary nets need a binding (source, load or open): {', '.join(unbound)}")
    sources = {}
    for i, (net, b) in enumerate(sorted(bindings.items())):
        line = binding_line(i, net, b)
        if line:
            lines.append(line)
            sources[net] = line.split()[0]
    head = [f".include {name}" for name in files]
    return {"netlist": "\n".join(head + lines) + "\n", "files": files, "models": used,
            "nodes": {n: node(n) for n in sorted(nets | set(bindings))}, "sources": sources, "estimates": est}
