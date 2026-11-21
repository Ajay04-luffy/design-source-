"""Run kicad-cli DRC on a board (project + rule files must sit beside it with the same base name) and print a short summary.
usage: python3 -I drc.py board.kicad_pcb [max_lines]   -> writes board_drc.json next to the board"""
import sys, os, json, subprocess, collections
brd = os.path.abspath(sys.argv[1]); out = brd.replace(".kicad_pcb", "_drc.json"); n = int(sys.argv[2]) if len(sys.argv) > 2 else 25
base = brd.rsplit(".", 1)[0]
assert os.path.exists(base + ".kicad_pro") and os.path.exists(base + ".kicad_dru"), "project/rule file missing beside the board"
subprocess.run(["/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", out, brd], capture_output=True)
d = json.load(open(out))
c = collections.Counter((v["severity"], v["type"]) for v in d["violations"])
print("errors:", sum(v for (s, _), v in c.items() if s == "error"), dict(c), "| unconnected (capped 499):", len(d["unconnected_items"]))
for v in [v for v in d["violations"] if v["severity"] == "error"][:n]:
    print(" ", v["type"], " | ".join(i["description"][:60] + " @%.2f,%.2f" % (i["pos"]["x"], i["pos"]["y"]) for i in v["items"]))
