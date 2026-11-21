"""Keep only some unconnected items of a DRC / job json (a maze.py job file).
    python3 -I jobs_filter.py in.json 'net regex' out.json ['description regex' [not]]
An item is kept when both ends' nets match, and (if given) any end's description matches the second regex (or none does, with 'not')."""
import sys, re, json
rx = re.compile(sys.argv[2]); d = json.load(open(sys.argv[1]))
dx = re.compile(sys.argv[4]) if len(sys.argv) > 4 else None; inv = "not" in sys.argv[5:]
net = lambda i: (re.search(r"\[([^\]]+)\]", i["description"]) or [None, ""])[1]
keep = [u for u in d["unconnected_items"] if all(rx.search(net(i)) for i in u["items"])
        and (dx is None or any(dx.search(i["description"]) for i in u["items"]) != inv)]
json.dump({"unconnected_items": keep}, open(sys.argv[3], "w")); print("jobs kept:", len(keep), sorted({net(u["items"][0]) for u in keep}))
