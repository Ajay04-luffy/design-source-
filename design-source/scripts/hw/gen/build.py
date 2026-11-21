"""Build the whole schematic: python3 -I hw/gen/build.py  (writes hw/mainboard/)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sch import Design
import power, mcu, drivers, safety, periph, comms, cm5
d = Design(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mainboard"))
for m in (power, mcu, drivers, safety, periph, comms, cm5): m.build(d)
single = d.write()
print("parts:", len(d.refs), " nets:", len(d.nets))
print("single-pin nets (must be explained or cross-sheet):", sorted(single))
print("missing footprints:", d.missing_fp)
print("symbol pins without a footprint pad:", len(d.pad_errors)); [print("  ", e) for e in sorted(set(e.split(" ", 1)[1] for e in d.pad_errors))[:40]]
print("footprint pads with no symbol pin (review):"); [print("  ", k[1], "on", k[0].split(":")[1], v[:12]) for k, v in sorted(d.unused_pads.items())]
