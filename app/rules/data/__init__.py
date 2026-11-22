"""Cited rule data (YAML). Every value carries file + page|section + excerpt; tests/test_rule_data.py checks each excerpt."""
import os
import re

import yaml

from app.core.evidence import Evidence, cap

HERE = os.path.dirname(__file__)


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return yaml.safe_load(f)


def citation(c):
    """A data citation -> DATASHEET-CITED evidence (documents and design references alike carry file + page/section).
    match (exact/series) is given for datasheets; the data test checks it against INDEX.csv."""
    return Evidence(label="DATASHEET-CITED", file=c["file"], page=c.get("page"), section=c.get("section"),
                    match=c.get("match"), excerpt=cap(c["excerpt"]))


def part_limits(value):
    """[(pin name -> {min, max}, citation)] entries for a part value (matched by prefix substring)."""
    return [(e["pins"], e["cite"]) for e in load("parts.yaml")["parts"] if e["match"] in (value or "")]


NAMED = re.compile(r"^\+(\d+)V(\d*)(_|$)")


def rail_voltage(net):
    """(min, max, citation|None) for a rail, or None if unknown. +3V3 / +12V_GATE / +5V_IO: from the net name."""
    for r in load("rails.yaml")["rails"]:
        if re.search(r["net"], net):
            return r["min"], r["max"], r["cite"]
    m = NAMED.match(net)
    if m:
        v = float(f"{m.group(1)}.{m.group(2) or 0}")
        return v, v, None
    return None
