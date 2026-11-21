"""Board-to-schematic match against the frozen part list / netlist (hw/mainboard/partlist.json, netlist.json). KiCad Python:
    parity.py board.kicad_pcb
Counts: references missing / duplicated, pads whose net differs from the netlist, extra parts (mounting holes reported separately)."""
import sys, json, os, collections, pcbnew
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = {p["ref"]: p for p in json.load(open(f"{ROOT}/mainboard/partlist.json")) if p["fp"]}
N = json.load(open(f"{ROOT}/mainboard/netlist.json"))
b = pcbnew.LoadBoard(sys.argv[1])
refs = collections.Counter(f.GetReference() for f in b.GetFootprints())
missing = [r for r in P if refs[r] == 0]; dup = [r for r in P if refs[r] > 1]
extra = [r for r in refs if r not in P]; holes = [r for r in extra if r.startswith("H") and r[1:].isdigit()]
bad = []
for f in b.GetFootprints():
    r = f.GetReference()
    if r not in P: continue
    for p in f.Pads():
        if not p.GetNumber(): continue
        want = P[r]["pins"].get(p.GetNumber())
        if (want or "") != p.GetNetname(): bad.append(f"{r}.{p.GetNumber()} board={p.GetNetname()!r} netlist={want!r}")
# netlist side: every net member present as a pad with that net
pads = {(f.GetReference(), p.GetNumber()): p.GetNetname() for f in b.GetFootprints() for p in f.Pads() if p.GetNumber()}
nl_bad = [f"{m} ({n})" for n, ms in N.items() for m in ms if not m.startswith("#") and pads.get(tuple(m.rsplit(".", 1))) != n]
print(f"parts in netlist {len(P)} | missing on board {len(missing)} {missing[:5]} | duplicated {len(dup)} | extra {len(extra) - len(holes)} {[r for r in extra if r not in holes][:5]} (+{len(holes)} mounting holes)")
print(f"pads with wrong net {len(bad)} {bad[:5]} | netlist pins not found with their net {len(nl_bad)} {nl_bad[:5]}")
