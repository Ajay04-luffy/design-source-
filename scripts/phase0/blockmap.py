"""Phase 0 block map: derives functional blocks from schematic-reference.json circuits + mainboard.net.
Run: python3 scripts/phase0/blockmap.py > data/phase0/blockmap.md (data-derived; prose lives in design-overview.md)."""
import collections, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ref = json.load(open(os.path.join(ROOT, "design-source/docs/schematic-reference/schematic-reference.json")))

sheet_block = {s: c["key"] for c in ref["circuits"] for s in c["sheets"]}
part_block = {r: sheet_block.get(p["sheet"], p["sheet"]) for r, p in ref["parts"].items()}
blocks = collections.OrderedDict((c["key"], c) for c in ref["circuits"])

rails, iface = collections.defaultdict(set), collections.defaultdict(lambda: collections.defaultdict(set))
for name, n in ref["nets"].items():
    bs = {part_block[p["ref"]] for p in n["pins"] if p["ref"] in part_block}
    if name == "GND" or name.startswith("unconnected-"):
        continue
    power = n.get("class") == "Power" or re.match(r"^[+]|^(VIN|VMOT|VBUS|VDDA|CM5_3V3)", name)
    for b in bs:
        if power:
            rails[b].add(name)
        else:
            for o in bs - {b}:
                iface[b][o].add(name)

assert set(part_block.values()) <= set(blocks), set(part_block.values()) - set(blocks)
print("| # | Block | Sheets | Parts | Main ICs / switches | Rails | Interfaces (signal nets shared with) | Checks |")
print("|---|---|---|---|---|---|---|---|")
for key, c in blocks.items():
    refs = sorted((r for r, b in part_block.items() if b == key), key=lambda r: (re.sub(r"\d", "", r), int(re.sub(r"\D", "", r) or 0)))
    ics = collections.OrderedDict()
    for r in refs:
        if re.match(r"^(U|Q)\d", r):
            ics.setdefault(ref["parts"][r]["value"], []).append(r)
    ic_txt = "; ".join(f"{v} ({','.join(rs) if len(rs) <= 3 else rs[0] + '…' + rs[-1] + f' ×{len(rs)}'})" for v, rs in ics.items())
    if_txt = "; ".join(f"**{o}**: {len(ns)} ({', '.join(sorted(ns)[:4])}{'…' if len(ns) > 4 else ''})" for o, ns in sorted(iface[key].items()))
    chk = [x["id"] for x in c["checks"]]
    print(f"| {c['no']} | **{key}**: {c['title']} | {', '.join(c['sheets'])} | {len(refs)} | {ic_txt} | "
          f"{', '.join(sorted(rails[key]))} | {if_txt} | {chk[0]}…{chk[-1]} ({len(chk)}) |")
assert sum(1 for b in part_block.values()) == 1179
