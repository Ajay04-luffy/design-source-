"""Measure every footprint used (courtyard box, pad box, through-hole flag). Run with KiCad's Python."""
import json, os, sys, pcbnew
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KFP = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"
parts = json.load(open(f"{ROOT}/mainboard/partlist.json")); out = {}
for fpid in sorted({p["fp"] for p in parts if p["fp"]}):
    lib, name = fpid.split(":")
    path = f"{ROOT}/mainboard/mainboard.pretty" if lib == "mainboard" else f"{KFP}/{lib}.pretty"
    fp = pcbnew.FootprintLoad(path, name)
    if fp is None: out[fpid] = None; print("LOAD FAIL", fpid); continue
    mm = pcbnew.ToMM; rec = {}
    for r in (0, 90, 180, 270):
        fp.SetOrientationDegrees(r); xs, ys = [], []
        for g in fp.GraphicalItems():
            if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                bb = g.GetBoundingBox(); xs += [bb.GetLeft(), bb.GetRight()]; ys += [bb.GetTop(), bb.GetBottom()]
        src = "courtyard"
        pm = pcbnew.FromMM(0.2)                                  # pads always count (some library courtyards are smaller than the pads)
        for pad in fp.Pads():
            bb = pad.GetBoundingBox(); xs += [bb.GetLeft() - pm, bb.GetRight() + pm]; ys += [bb.GetTop() - pm, bb.GetBottom() + pm]
        if len(xs) == 2 * len(list(fp.Pads())):
            src = "pads+fab"
            for g in fp.GraphicalItems():
                if g.GetLayer() in (pcbnew.F_Fab, pcbnew.F_SilkS):
                    bb = g.GetBoundingBox(); xs += [bb.GetLeft(), bb.GetRight()]; ys += [bb.GetTop(), bb.GetBottom()]
        rec[str(r)] = dict(x0=round(mm(min(xs)), 3), y0=round(mm(min(ys)), 3), x1=round(mm(max(xs)), 3), y1=round(mm(max(ys)), 3),
                           pads={pad.GetNumber(): [round(mm(pad.GetPosition().x), 3), round(mm(pad.GetPosition().y), 3)] for pad in fp.Pads() if pad.GetNumber()})
    th = any(pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH for pad in fp.Pads())
    out[fpid] = dict(rec["0"], th=th, src=src, rot=rec)
json.dump(out, open(f"{ROOT}/pcb/fpsizes.json", "w"), indent=0)
area = 0
import collections
cnt = collections.Counter(p["fp"] for p in parts if p["fp"])
for f, n in cnt.most_common():
    if out[f]: area += n * (out[f]["x1"] - out[f]["x0"]) * (out[f]["y1"] - out[f]["y0"])
print(len(out), "footprints; total courtyard area mm2:", round(area), "; no courtyard:", [f.split(":")[1] for f, v in out.items() if v and v["src"] != "courtyard"])
for f, n in cnt.most_common(60):
    v = out[f]; w, h = v["x1"] - v["x0"], v["y1"] - v["y0"]
    if w * h * n > 250: print(f"{n:4} {f.split(':')[1][:46]:46} {w:6.1f} x {h:5.1f}  area {round(w*h*n)}")
