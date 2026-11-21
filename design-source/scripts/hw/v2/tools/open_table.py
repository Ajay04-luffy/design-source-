"""Per-link table of the open connections of a board, each mapped to its routing job (R1b).
    python3 -I open_table.py board_drc.json c3/pair_jobs.json
Job kinds: 'pair <id> <P>/<N>' (index in pair_jobs.json, routed by pairs.py), 'single' (c3_route.sh, maze.py nopairs), 'outside'
(one of the 3 links outside the corner). Flags each end outside the corner box (x 262-338, y 0-121) and each end inside a protected
area (processor cluster x 177.4-214.6 y 108.4-145.6 from placement.json; driver row y >= 153; power input VIN / VMOT; heaters HTR)."""
import sys, re, json
d = json.load(open(sys.argv[1])); pj = json.load(open(sys.argv[2]))
BOX = (262.0, 0.0, 338.5, 121.0)
PROT = {"processor cluster": (177.4, 108.4, 214.6, 145.6), "driver row": (0, 153.0, 338.5, 220.5), "power input VIN": (7.0, 7.0, 94.5, 50.83),
        "power input VMOT": (7.0, 111.0, 111.5, 149.9), "heaters": (95.6, 0.17, 140.7, 46.5)}
OUT3 = {"BRK_12V", "TH3"}
net = lambda i: (re.search(r"\[([^\]]+)\]", i["description"]) or [None, ""])[1]
inr = lambda r, p: r[0] <= p["x"] <= r[2] and r[1] <= p["y"] <= r[3]
pair_of = {}
for k, j in enumerate(pj):
    for n in (j["p"], j["n"]): pair_of.setdefault(n, []).append((k, j))
rows = []
for u in d["unconnected_items"]:
    a, b = u["items"]; n = net(a)
    if n in pair_of: job = "pair " + " + ".join(f"{k} {j['p']}/{j['n']} ({j['a']}-{j['b']})" for k, j in pair_of[n])   # a net with two legs: both jobs
    elif n in OUT3 or (n == "CM5_3V3" and any(abs(i["pos"]["x"] - 211.3) < 0.2 for i in (a, b))): job = "outside (R2 step: move blocking part/via)"
    else: job = "single (c3_route.sh, maze.py nopairs)"
    out = [i for i in (a, b) if not inr(BOX, i["pos"])]
    prot = sorted({name for i in (a, b) for name, r in PROT.items() if inr(r, i["pos"])})
    rows.append((job.split()[0], n, job, " | ".join(f"{i['description'][:48]} @{i['pos']['x']:.2f},{i['pos']['y']:.2f}" for i in (a, b)),
                 "end outside corner" if out else "", ", ".join(prot)))
rows.sort()
for r in rows: print(f"{r[1]:14} | {r[2]:42} | {r[3]} | {r[4]} {('| IN ' + r[5]) if r[5] else ''}")
print("total", len(rows), "| pair", sum(r[0] == "pair" for r in rows), "| single", sum(r[0] == "single" for r in rows), "| outside", sum(r[0] == "outside" for r in rows),
      "| with an end outside the corner", sum(bool(r[4]) for r in rows), "| touching a protected area", sum(bool(r[5]) for r in rows))
