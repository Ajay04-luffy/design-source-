"""Export the KiCad BOM and reduce it to unique lines. usage: bom_unique.py  (run from repo root)"""
import csv, collections, re, json, subprocess
K = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
subprocess.run([K, "sch", "export", "bom", "--fields", "Reference,Value,Footprint,LCSC,MPN,${QUANTITY}", "--group-by", "Value,Footprint", "--ref-range-delimiter", "",
                "-o", "hw/out/bom-draft.csv", "hw/mainboard/mainboard.kicad_sch"], capture_output=True)
g = collections.OrderedDict()
for r in csv.DictReader(open("hw/out/bom-draft.csv")):
    refs = r["Reference"].split(","); pre = re.match(r"[A-Z#]+", refs[0]).group(0)
    if pre == "TP": continue
    k = (pre, pre if pre in ("J", "JP", "SW") else r["Value"], r["Footprint"].split(":")[-1])
    e = g.setdefault(k, [0, [], r.get("LCSC", "")]); e[0] += int(r["QUANTITY"]); e[1] += refs
json.dump([[*k, v[2], v[0]] for k, v in g.items()], open("hw/out/bom-unique.json", "w"))
json.dump({"|".join(k): v[1] for k, v in g.items()}, open("hw/out/bom-refs.json", "w"))
print(len(g), "unique lines,", sum(v[0] for v in g.values()), "parts;", sum(1 for v in g.values() if not v[2]), "lines without LCSC")
