"""Verify the KiCad-exported netlist equals the generator's intended netlist, and run ERC.
usage: check.py <outdir>"""
import json, re, subprocess, sys
K = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
out = sys.argv[1]; sch = f"{out}/mainboard.kicad_sch"
subprocess.run([K, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", f"{out}/mainboard.net", sch], capture_output=True)
t = open(f"{out}/mainboard.net").read(); t = t[t.index("(nets"):]
kic = {}
for blk in re.split(r"\(net\s*\(code", t)[1:]:
    name = re.search(r'\(name "([^"]*)"', blk).group(1).lstrip("/")
    kic[name] = {f"{r}.{p}" for r, p in re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"', blk)}
want = {n: {x for x in v if not x.startswith("#")} for n, v in json.load(open(f"{out}/netlist.json")).items()}
kic = {n: {x for x in v if not x.startswith("#")} for n, v in kic.items()}
kic = {n: v for n, v in kic.items() if not n.startswith("unconnected-")}
bad = 0
for n in sorted(set(want) | set(kic)):
    if want.get(n, set()) != kic.get(n, set()):
        bad += 1; print("NET MISMATCH", n, "want-only", sorted(want.get(n, set()) - kic.get(n, set()))[:6], "kicad-only", sorted(kic.get(n, set()) - want.get(n, set()))[:6])
print(f"netlist: {len(want)} nets intended, {len(kic)} in KiCad, {bad} mismatches")
r = subprocess.run([K, "sch", "erc", "--severity-all", "-o", f"{out}/erc.rpt", sch], capture_output=True, text=True)
rpt = open(f"{out}/erc.rpt").read()
kinds = {}
for k in re.findall(r"^\[(\w+)\]", rpt, re.M): kinds[k] = kinds.get(k, 0) + 1
print("ERC:", re.search(r"Errors \d+\s+Warnings \d+", rpt).group(0), kinds)
sys.exit(1 if bad else 0)
