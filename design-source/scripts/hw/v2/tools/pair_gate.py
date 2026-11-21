"""Pair acceptance gate (R2). KiCad Python:
    pair_gate.py board.kicad_pcb snap out.json              list every track/via uuid before the pair router runs
    pair_gate.py board.kicad_pcb gate pre.json jobs.json    measure every pair in jobs.json; a pair that misses a target loses ALL the
                                                            copper the pair router added for it (and its new ground vias): routed as a
                                                            pair or not at all. Edits the board in place; prints one line per pair.
Targets (work order): both nets complete (no open link left on P or N), side by side >= 80 % of P's length (N within 0.45 mm centre
distance, as pairlen.py), mismatch <= the job's tol (0.15 mm HDMI/DSI/CAM, 0.5 mm USB), <= 2 layer changes (pairlen "vias P/N 2/2"),
a ground via within 1.2 mm of every pair via."""
import sys, json, math, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM; MODE = sys.argv[2]
if MODE == "snap":
    json.dump([t.m_Uuid.AsString() for t in b.GetTracks()], open(sys.argv[3], "w")); print("snapshot items:", len(b.GetTracks())); sys.exit()
pre = set(json.load(open(sys.argv[3]))); jobs = json.load(open(sys.argv[4]))
pairs = []
for j in jobs:
    k = (j["p"], j["n"])
    if k not in [p[0] for p in pairs]: pairs.append((k, j["tol"]))
    else: i = [p[0] for p in pairs].index(k); pairs[i] = (k, max(pairs[i][1], j["tol"]))
b.BuildConnectivity(); con = b.GetConnectivity()
pads_of = collections.defaultdict(list)
for p in b.GetPads(): pads_of[p.GetNetname()].append(p)
def complete(net):                                                 # all pads of the net in one copper group (per-net ratsnest fails in KiCad 10)
    ps = pads_of.get(net, [])
    if not ps: return False
    got = {i.m_Uuid.AsString() for i in con.GetConnectedItems(ps[0]) if i.Type() == pcbnew.PCB_PAD_T} | {ps[0].m_Uuid.AsString()}
    return all(p.m_Uuid.AsString() in got for p in ps)
tr = collections.defaultdict(list); vias = collections.defaultdict(list); gndv = []
for t in b.GetTracks():
    n = t.GetNetname()
    if t.Type() == pcbnew.PCB_VIA_T:
        vias[n].append(t)
        if n == "GND": gndv.append(t)
    else: tr[n].append(t)
def seg(t): return (MM(t.GetStart().x), MM(t.GetStart().y)), (MM(t.GetEnd().x), MM(t.GetEnd().y)), t.GetLayer()
def d_pt_seg(p, a, z):
    vx, vy = z[0] - a[0], z[1] - a[1]; ll = vx * vx + vy * vy; u = 0 if ll == 0 else max(0, min(1, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / ll))
    return math.hypot(p[0] - a[0] - u * vx, p[1] - a[1] - u * vy)
def coupled(pn, nn):
    tot = cov = 0.0; S = [seg(t) for t in tr[nn]]
    for t in tr[pn]:
        a, z, l = seg(t); k = max(1, int(math.hypot(z[0] - a[0], z[1] - a[1]) / 0.1))
        for i in range(k):
            p = (a[0] + (z[0] - a[0]) * (i + 0.5) / k, a[1] + (z[1] - a[1]) * (i + 0.5) / k); w = math.hypot(z[0] - a[0], z[1] - a[1]) / k
            tot += w; cov += w if any(l2 == l and d_pt_seg(p, a2, z2) < 0.45 for a2, z2, l2 in S) else 0
    return cov / tot if tot else 0.0
removed = 0
print(f"{'pair':12} {'layers':28} {'len P':>7} {'len N':>7} {'mismatch':>8} {'vias P/N':>8} {'side':>5} {'gnd via':>7}  verdict")
for (P, N), tol in pairs:
    lp, ln = sum(MM(t.GetLength()) for t in tr[P]), sum(MM(t.GetLength()) for t in tr[N])
    lay = sorted({b.GetLayerName(t.GetLayer()) for t in tr[P] + tr[N]})
    vp, vn = len(vias[P]), len(vias[N]); side = coupled(P, N)
    near = lambda v, r: any((g.GetPosition() - v.GetPosition()).EuclideanNorm() < pcbnew.FromMM(r) for g in gndv)
    def partner(v, other): return [w for w in other if (w.GetPosition() - v.GetPosition()).EuclideanNorm() < pcbnew.FromMM(1.0)]
    # a layer change = a P via with its N partner (pairs.py puts them 0.8 mm apart and a ground via on their axis 1.15-1.4 mm from
    # the pair's centre): it has its ground via when either via of the pair has one within 1.2 mm
    lone = [v for v, other in [(v, vias[N]) for v in vias[P]] + [(v, vias[P]) for v in vias[N]]
            if not near(v, 1.2) and not any(near(w, 1.2) for w in partner(v, other))]
    why = []
    if not (complete(P) and complete(N)): why.append("not complete")
    if side < 0.8: why.append(f"side {side:.0%}")
    if abs(lp - ln) > tol: why.append(f"mismatch {abs(lp - ln):.3f} > {tol}")
    if vp > 2 or vn > 2: why.append(f"vias {vp}/{vn}")
    if lone: why.append(f"{len(lone)} pair vias without ground via")
    new = [t for t in tr[P] + tr[N] + vias[P] + vias[N] if t.m_Uuid.AsString() not in pre]
    verdict = "PASS" if not why else ("FAIL, removed " + str(len(new)) + " new items: " + "; ".join(why) if new else "FAIL (nothing new to remove): " + "; ".join(why))
    if why and new:
        pv = [v for v in vias[P] + vias[N] if v.m_Uuid.AsString() not in pre]
        new += [g for g in gndv if g.m_Uuid.AsString() not in pre and any((g.GetPosition() - v.GetPosition()).EuclideanNorm() < pcbnew.FromMM(1.5) for v in pv)]
        for t in {t.m_Uuid.AsString(): t for t in new}.values(): b.Remove(t); removed += 1
    name = P[:-1] if P.endswith("P") else P[:-3] + "_D"
    print(f"{name:12} {','.join(lay):28} {lp:7.2f} {ln:7.2f} {abs(lp - ln):8.3f} {vp:>4}/{vn:<3} {side:5.0%} {len(lone):>7}  {verdict}")
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[1], b); print("pair copper removed:", removed)
