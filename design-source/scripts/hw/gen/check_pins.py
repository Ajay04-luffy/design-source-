"""Check every peripheral signal in pinmap.py exists on that pin in ST's official pin data (STM32_open_pin_data).
usage: check_pins.py STM32H743IITx.xml"""
import re, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pinmap import PINS
import xml.etree.ElementTree as ET
avail = {}
for p in ET.parse(sys.argv[1]).getroot():
    if p.tag.endswith("Pin") and p.get("Type") == "I/O":
        avail[re.split(r"[-/ ]", p.get("Name"))[0]] = (p.get("Position"), {x.get("Name") for x in p})
bad = 0
for net, (pin, sig) in sorted(PINS.items()):
    if pin not in avail: bad += 1; print("NO SUCH PIN", net, pin); continue
    if sig and sig not in avail[pin][1]: bad += 1; print("FUNCTION NOT ON PIN", net, pin, sig, "available:", sorted(s for s in avail[pin][1] if sig.split("_")[0] in s))
print(f"{len(PINS)} signals checked against ST data, {sum(1 for _, s in PINS.values() if s)} with a peripheral function, {bad} problems; {len(avail)} I/O pins on package, {len(PINS)} used")
sys.exit(1 if bad else 0)
