"""Functional blocks from schematic-reference circuits + nets (ported from scripts/phase0/blockmap.py)."""
import collections
import re

GENERIC = {"power": "power", "drvpwr": "power", "mcu": "mcu", "drv": "motor", "safety": "protection",
           "fans": "connector", "inputs": "sensor", "temps": "sensor", "misc": "misc", "can": "comms",
           "usb": "comms", "cm5": "processor"}
RAIL_RE = re.compile(r"^[+]|^(VIN|VMOT|VBUS|VDDA|CM5_3V3)")


def is_rail(name, cls):
    return cls == "Power" or bool(RAIL_RE.match(name))


def build_blocks(ref, model=None):
    """Blocks = the reference's circuits (titles, sheets, check ids); membership, rails and interfaces come from the
    model's sheets and nets when a model is given (so mutated designs are mapped by what the schematic says)."""
    sheet_block = {s: c["key"] for c in ref["circuits"] for s in c["sheets"]}
    if model is not None:
        part_block = {r: sheet_block[p["sheet"]] for r, p in model.parts.items() if p["sheet"] in sheet_block}
        nets = {name: (n["cls"], [r for r, _ in n["nodes"]]) for name, n in model.nets.items()}
    else:
        part_block = {r: sheet_block[p["sheet"]] for r, p in ref["parts"].items()}
        nets = {name: (n.get("class"), [p["ref"] for p in n["pins"]]) for name, n in ref["nets"].items()}
    rails = collections.defaultdict(set)
    iface = collections.defaultdict(lambda: collections.defaultdict(set))
    for name, (cls, refs) in nets.items():
        if name == "GND" or name.startswith("unconnected-"):
            continue
        bs = {part_block[r] for r in refs if r in part_block}
        for b in bs:
            if is_rail(name, cls):
                rails[b].add(name)
            else:
                for o in bs - {b}:
                    iface[b][o].add(name)
    blocks = []
    for c in ref["circuits"]:
        k = c["key"]
        blocks.append({"key": k, "no": int(c["no"]), "title": c["title"], "generic_type": GENERIC.get(k, "misc"),
                       "purpose": c.get("purpose"), "sheets": c["sheets"],
                       "refs": sorted(r for r, b in part_block.items() if b == k),
                       "rails": sorted(rails[k]), "interfaces": {o: sorted(ns) for o, ns in sorted(iface[k].items())},
                       "check_ids": [x["id"] for x in c["checks"]]})
    return blocks, part_block
