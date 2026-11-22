"""Component value parsing: '2.2k' -> 2200, '100n 100V' -> 1e-7, '4R7' -> 4.7, '0R025' / '25m' -> 0.025."""
import re

MULT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "R": 1.0}
NUM = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([pnuµmkKMR]?)(\d*)\s*(?:R|Ω|ohm|[FHVfh])?(?:[\s%,]|$)")


def parse_value(text):
    """Leading magnitude of a component value, in base units; None if it isn't a plain value (e.g. 'SS14')."""
    m = NUM.match(text or "")
    if not m:
        return None
    whole, unit, frac = m.groups()
    if frac and unit:  # 4R7, 2k2, 0R025: unit letter as decimal point
        return float(f"{whole}.{frac}") * MULT[unit]
    return float(whole) * MULT[unit]
