"""Calculators for the Re-calculate checks. Each compares a worst-case result with a *requirement* (a cited datasheet
limit, the cited ranges of the parts on a rail, or a cited design target) and reports the margin:
  upper limit: (limit - worst) / limit        lower limit: (worst - limit) / worst
The number in the check text is shown as extra information only. Inputs not cited (e.g. a resistor tolerance that
isn't printed in the part value) are named estimates, and the engine then requires a 30 % margin for a PASS."""
import re

from app.rules import conditions, data
from app.rules.engine import Result, method
from app.rules.graph import GND, ic
from app.rules.values import parse_value

DEFAULT_R_TOL = 0.01  # ESTIMATE when used: resistor tolerance not printed in the value


def r_tol(m, ref, estimates):
    """Resistor tolerance from its value text (e.g. '2.5mR 1% 2512'), else the default as a named estimate."""
    t = re.search(r"(\d+(?:\.\d+)?)\s*%", m.parts[ref]["value"])
    if t:
        return float(t.group(1)) / 100
    estimates.append(f"ESTIMATE: {ref} tolerance ±{DEFAULT_R_TOL:.0%} (not printed in its value '{m.parts[ref]['value']}')")
    return DEFAULT_R_TOL


def margin_upper(limit, worst):
    return (limit - worst) / limit


def margin_lower(limit, worst):
    return (worst - limit) / worst


def resistors_between(m, net_a, net_b):
    out = []
    for p in m.pins_on(net_a):
        if p["ref"].startswith("R"):
            others = [q["net"] for q in m.pins_of(p["ref"]) if q["pin"] != p["pin"]]
            if others == [net_b]:
                out.append(p["ref"])
    return out


def output_rail(m, reg):
    """The rail a switching regulator makes: its SW net -> inductor -> other side."""
    sw = next((p["net"] for p in m.pins_of(reg) if p["name"] in ("SW", "PH", "LX")), None)
    for p in m.pins_on(sw or ""):
        if p["ref"].startswith("L"):
            return next(q["net"] for q in m.pins_of(p["ref"]) if q["net"] != sw)
    return None


def consumer_band(m, rail):
    """Intersection of the cited recommended ranges of the IC power pins on this rail (and the rail's own cited band)."""
    lo, hi, cites, who = None, None, [], []
    for p in m.pins_on(rail):
        if not (ic(p["ref"]) and p["type"].startswith("power_in")):
            continue
        lim = next(((pins[p["name"]], c) for pins, c in data.part_limits(m.parts[p["ref"]]["value"]) if p["name"] in pins), None)
        if lim:
            (rng, c) = lim
            lo, hi = max(lo or rng["min"], rng["min"]), min(hi or rng["max"], rng["max"])
            if c not in cites:
                cites.append(c)
            if f"{p['ref']}.{p['name']}" not in who:
                who.append(f"{p['ref']}.{p['name']}")
    rv = data.rail_voltage(rail)
    if rv and rv[2] and rv[0] < rv[1]:  # a cited band for the rail itself (e.g. +5V_CM5: 4.75-5.25 V module input)
        lo, hi = max(lo or rv[0], rv[0]), min(hi or rv[1], rv[1])
        cites.append(rv[2])
        who.append(f"{rail} (cited band)")
    return lo, hi, cites, who


@method("calc:regulator_vout")
def regulator_vout(ctx, rule):
    """Vout = Vref x (1 + Rtop/Rbot), worst case over Vref and resistor tolerances, against the cited supply ranges
    of the parts on the output rail. The divider is found from the regulator's FB pin."""
    m, out = ctx.model, []
    for reg, cfg in rule.params["regulators"].items():
        if reg not in m.parts:
            continue
        rail, est = output_rail(m, reg), []
        fb = next((p["net"] for p in m.pins_of(reg) if p["name"] == "FB"), None)
        top, bot = resistors_between(m, fb or "", rail or ""), resistors_between(m, fb or "", GND)
        if not (rail and len(top) == 1 and len(bot) == 1):
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{reg}: feedback divider not found (rail {rail}, FB {fb}, top {top}, bottom {bot})",
                              refs=[reg], check_ids=cfg.get("checks", [])))
            continue
        rt, rb = parse_value(m.parts[top[0]]["value"]), parse_value(m.parts[bot[0]]["value"])
        tt, tb = r_tol(m, top[0], est), r_tol(m, bot[0], est)
        vr, vmin, vmax, vcite = cfg["vref"], cfg["vref_min"], cfg["vref_max"], cfg["cite"]
        nom = vr * (1 + rt / rb)
        lo = vmin * (1 + rt * (1 - tt) / (rb * (1 + tb)))
        hi = vmax * (1 + rt * (1 + tt) / (rb * (1 - tb)))
        blo, bhi, bcites, who = consumer_band(m, rail)
        ev = [ctx.tool(f"netlist: {reg} FB={fb}; {top[0]} {m.parts[top[0]]['value']} to {rail}; {bot[0]} {m.parts[bot[0]]['value']} to GND")]
        ev += [data.citation(c) for c in (vcite if isinstance(vcite, list) else [vcite])] + [data.citation(c) for c in bcites]
        detail = {"vout_nominal": round(nom, 4), "vout_min": round(lo, 4), "vout_max": round(hi, 4), "rail": rail,
                  "requirement": [blo, bhi], "consumers": who, "check_text": cfg.get("check_text"),
                  "conditions": [c for vc in (vcite if isinstance(vcite, list) else [vcite]) for c in conditions.evaluate(m, reg, vc.get("conditions"))]}
        base = (f"{reg} -> {rail}: Vout {nom:.3f} V nominal, worst case {lo:.3f}–{hi:.3f} V "
                f"(Vref {vmin}–{vmax} V cited; {top[0]}/{bot[0]})")
        if cfg.get("check_text"):
            base += f"; check text says {cfg['check_text']} (information only)"
        if blo is None:
            out.append(Result(rule.id, "NEEDS-REVIEW", base + f"; no cited supply range for the parts on {rail}",
                              refs=[reg, top[0], bot[0]], nets=[rail], evidence=ev, estimates=est, detail=detail,
                              check_ids=cfg.get("checks", [])))
            continue
        mg = min(margin_upper(bhi, hi), margin_lower(blo, lo))
        status = "PASS" if blo <= lo and hi <= bhi else "FAIL"
        out.append(Result(rule.id, status, base + f"; requirement {blo:g}–{bhi:g} V from {', '.join(who[:4])}"
                          f"{'…' if len(who) > 4 else ''}; margin {mg:.1%}", refs=[reg, top[0], bot[0]], nets=[rail],
                          evidence=ev, estimates=est, margin=round(mg, 4), detail=detail, check_ids=cfg.get("checks", []),
                          fix=None if status == "PASS" else f"change {top[0]}/{bot[0]} so {rail} stays inside {blo:g}–{bhi:g} V"))
    return out


@method("calc:sense_current_limit")
def sense_current_limit(ctx, rule):
    """Hot-swap electronic breaker: I = V(VCC-SENSE) threshold / Rsense, worst case, must stay above the load the
    input is fused for (the breaker must not trip before the fuse)."""
    m, out, p = ctx.model, [], rule.params
    for ctl in p["controllers"]:
        if ctl not in m.parts:
            continue
        vcc = next((q["net"] for q in m.pins_of(ctl) if q["name"] == "VCC"), None)
        sense = next((q["net"] for q in m.pins_of(ctl) if q["name"] == "SENSE"), None)
        rs = resistors_between(m, vcc or "", sense or "")
        if len(rs) != 1:
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{ctl}: sense resistor between VCC ({vcc}) and SENSE ({sense}) not found",
                              refs=[ctl]))
            continue
        est = []
        r, tol = parse_value(m.parts[rs[0]]["value"]), r_tol(m, rs[0], est)
        imin, imax = p["vth_min"] / (r * (1 + tol)), p["vth_max"] / (r * (1 - tol))
        fuse = p["fuses"].get(ctl)
        fa = re.search(r"(\d+(?:\.\d+)?)\s*A\b", m.parts.get(fuse, {}).get("value", ""))
        if not fa:
            out.append(Result(rule.id, "NEEDS-REVIEW", f"{ctl}: fuse {fuse} rating not readable from its value", refs=[ctl]))
            continue
        load = float(fa.group(1))
        conds = (conditions.evaluate(m, ctl, p["threshold_cite"].get("conditions"))
                 + conditions.evaluate(m, ctl, p["vref_cite"].get("conditions")))
        mg = margin_lower(load, imin)
        status = "PASS" if imin > load else "FAIL"
        out.append(Result(rule.id, status,
                          f"{ctl}: breaker {p['vth_min']*1e3:g}–{p['vth_max']*1e3:g} mV / {rs[0]} {m.parts[rs[0]]['value']} = "
                          f"{imin:.1f}–{imax:.1f} A (worst case) vs the {load:g} A fused load; margin {mg:.1%}"
                          + (f"; check text says {p['check_text']} (information only)" if p.get("check_text") else ""),
                          refs=[ctl, rs[0], fuse], nets=[vcc, sense], margin=round(mg, 4), estimates=est,
                          evidence=[ctx.tool(f"netlist: {rs[0]} {m.parts[rs[0]]['value']} between {vcc} and {sense}; "
                                             f"input fuse {fuse} '{m.parts[fuse]['value']}'"),
                                    data.citation(p["threshold_cite"]), data.citation(p["vref_cite"])],
                          detail={"i_min": round(imin, 2), "i_max": round(imax, 2), "load_a": load, "fuse": fuse, "conditions": conds},
                          fix=None if status == "PASS" else f"raise the trip current above {load:g} A (smaller {rs[0]})"))
    return out


@method("calc:boot0_level")
def boot0_level(ctx, rule):
    """BOOT0 high level when an external driver pulls it up through a series resistor against the on-board pull-down:
    V = Vdrv x Rpd / (Rs + Rpd), worst case, against VIH = 0.17 x VDD + 0.6 V at the highest VDD (cited)."""
    m, p, est = ctx.model, rule.params, []
    rs, rpd = p["series"], p["pulldown"]
    if not (rs in m.parts and rpd in m.parts):
        return [Result(rule.id, "NEEDS-REVIEW", f"BOOT0 divider parts {rs}/{rpd} not found")]
    vs, vp = parse_value(m.parts[rs]["value"]), parse_value(m.parts[rpd]["value"])
    ts, tp = r_tol(m, rs, est), r_tol(m, rpd, est)
    est.append(f"ESTIMATE: driver output high = {p['vdrv']} V (the driving module's VOH is not cited)")
    worst = p["vdrv"] * vp * (1 - tp) / (vs * (1 + ts) + vp * (1 - tp))
    vih = 0.17 * p["vdd_max"] + 0.6
    mg = margin_lower(vih, worst)
    status = "PASS" if worst > vih else "FAIL"
    return [Result(rule.id, status, f"BOOT0 driven high through {rs} {m.parts[rs]['value']} against {rpd} {m.parts[rpd]['value']}: "
                   f"worst case {worst:.2f} V vs VIH {vih:.2f} V (0.17·VDD+0.6 at VDD {p['vdd_max']} V); margin {mg:.1%}"
                   + (f"; check text says {p['check_text']} (information only)" if p.get("check_text") else ""),
                   refs=[rs, rpd, "U11"], nets=["BOOT0"], margin=round(mg, 4), estimates=est,
                   evidence=[ctx.tool(f"netlist: {rs} {m.parts[rs]['value']} and {rpd} {m.parts[rpd]['value']} on BOOT0"),
                             data.citation(p["vih_cite"]), data.citation(p["vdd_cite"])],
                   detail={"v_worst": round(worst, 3), "vih": round(vih, 3),
                           "conditions": conditions.evaluate(m, "U11", p["vih_cite"].get("conditions"))})]


SAFE = {"min": min, "max": max, "abs": abs}


def formula_inputs(ctx, e, est, ev):
    """name -> (low, nominal, high) from netlist values (printed or default tolerance), cited ranges or named estimates."""
    from app.sim.netlist import tolerance
    m, vals = ctx.model, {}
    for name, src in e["inputs"].items():
        if "ref" in src:
            ref = src["ref"]
            v = parse_value(m.parts[ref]["value"])
            letter = "R" if ref.startswith("R") else "C" if ref.startswith("C") else "L"
            t, note = tolerance(letter, m.parts[ref]["value"])
            if note:
                est.append(note.replace("ESTIMATE: ", f"ESTIMATE: {ref}: "))
            vals[name] = (v * (1 - t), v, v * (1 + t))
            ev.append(ctx.tool(f"netlist: {ref} {m.parts[ref]['value']}"))
        elif "cite" in src:
            vals[name] = (src["min"], src.get("typ", (src["min"] + src["max"]) / 2), src["max"])
            c = data.citation(src["cite"])
            if c not in ev:
                ev.append(c)
        else:
            lo, nom, hi = src.get("min", src["value"]), src["value"], src.get("max", src["value"])
            vals[name] = (lo, nom, hi)
            est.append(f"ESTIMATE: {name} = {nom:g} ({src['estimate']})")
    return vals


@method("calc:formula")
def formula(ctx, rule):
    """Declarative worst-case calculators (defs/formulas.yaml): the expression is evaluated at every corner of its input
    ranges; the result is judged against a cited limit, an approved design target, or nothing (then NEEDS-REVIEW with the
    computed range). The number in the check text is information only."""
    import itertools
    from app.sim import targets
    out = []
    for e in rule.params["entries"]:
        est, ev = [], []
        vals = formula_inputs(ctx, e, est, ev)
        names = list(vals)
        f = lambda env: eval(e["expr"], {"__builtins__": {}, **SAFE}, env)  # expressions are committed data, not user input
        corners = [f(dict(zip(names, c))) for c in itertools.product(*[(lo, hi) for lo, _, hi in vals.values()])]
        lo, hi, nom = min(corners), max(corners), f({k: v[1] for k, v in vals.items()})
        k = e.get("scale", 1.0)
        unit = e.get("unit", "")
        txt = f"{e['what']}: {nom * k:.4g} {unit} nominal, worst case {lo * k:.4g}–{hi * k:.4g} {unit}"
        if e.get("check_text"):
            txt += f"; check text says {e['check_text']} (information only)"
        detail = {"subject": e["id"], "nominal": nom * k, "min": lo * k, "max": hi * k}
        lim = e.get("limit")
        if not lim:
            detail["uncited_requirement"] = [e.get("no_limit", "no requirement: the computed value is for the reviewer")]
            status, margin = "PASS", None
        else:
            src = lim["source"]
            if src == "target":
                ok_t, why = targets.status(lim["target"])
                if not ok_t:
                    detail["uncited_requirement"] = [why]
            else:
                ev.append(data.citation(src))
            mins = [(lo * k - lim["min"]) / abs(lim["min"])] if "min" in lim else []
            maxs = [(lim["max"] - hi * k) / abs(lim["max"])] if "max" in lim else []
            margin = min(mins + maxs)
            status = "PASS" if margin >= 0 else "FAIL"
            txt += " vs " + " and ".join(x for x in (f"≥ {lim['min']:g}" if "min" in lim else "", f"≤ {lim['max']:g}" if "max" in lim else "") if x) + f" {unit}; margin {margin:.1%}"
        out.append(Result(rule.id, status, txt, check_ids=[e["check"]], refs=e.get("refs", []), evidence=ev, estimates=est,
                          margin=None if margin is None else round(margin, 4), detail=detail,
                          fix=None if status != "FAIL" else e.get("fix")))
    return out


def rail_range(m, rail):
    """(min, max, citations, estimates) of a regulated rail from its regulator's worst case (defs/calc.yaml regulators),
    or None when no listed regulator makes it."""
    import os

    import yaml
    with open(os.path.join(os.path.dirname(__file__), "defs", "calc.yaml"), encoding="utf-8") as f:
        regs = next(d for d in yaml.safe_load(f) if d["id"] == "regulator_vout")["params"]["regulators"]
    for reg, cfg in regs.items():
        if reg not in m.parts or output_rail(m, reg) != rail:
            continue
        fb = next((p["net"] for p in m.pins_of(reg) if p["name"] == "FB"), None)
        top, bot = resistors_between(m, fb or "", rail), resistors_between(m, fb or "", GND)
        if len(top) != 1 or len(bot) != 1:
            return None
        est = []
        rt, rb = parse_value(m.parts[top[0]]["value"]), parse_value(m.parts[bot[0]]["value"])
        tt, tb = r_tol(m, top[0], est), r_tol(m, bot[0], est)
        lo = cfg["vref_min"] * (1 + rt * (1 - tt) / (rb * (1 + tb)))
        hi = cfg["vref_max"] * (1 + rt * (1 + tt) / (rb * (1 - tb)))
        cites = cfg["cite"] if isinstance(cfg["cite"], list) else [cfg["cite"]]
        return lo, hi, cites, [e + f" (regulator {reg} worst case for {rail})" for e in est]
    return None
