"""True open-connection count (kicad-cli's DRC report lists at most 499). Run with KiCad's Python: opens.py board.kicad_pcb"""
import sys, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); b.BuildConnectivity(); c = b.GetConnectivity()
print("open connections:", c.GetUnconnectedCount(False))
per = collections.Counter()
for code, net in b.GetNetsByNetcode().items():
    try:
        rn = c.GetRatsnestForNet(code)
        n = len(rn.GetEdges()) if rn else 0
        n = sum(1 for e in rn.GetEdges() if e.IsVisible()) if rn and n else n
    except Exception: n = -1
    if n: per[net.GetNetname()] = n
print("nets with opens:", len(per), per.most_common(25))
