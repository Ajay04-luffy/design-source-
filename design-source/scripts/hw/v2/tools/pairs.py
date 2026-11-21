"""Coupled pair router (Gate C2). KiCad Python: pairs.py board.kicad_pcb jobs.json [report.json]
A job joins one end of a pair to the next: {"p": net, "n": net, "a": ref | "stub", "b": ref | "stub", "tol": mm}.
Method: grid search (0.1 mm) for the pair's centre line with a corridor wide enough for both tracks (0.15 mm tracks, 0.4 mm apart,
0.15 mm to everything else), on one layer next to a ground plane (F, In2, In5, B). A layer change is a pair of vias 0.8 mm apart
with a ground via beside them; it costs as much as 30 mm of track, so it is used only when no single-layer path exists. The two
tracks are the centre line offset by +-0.2 mm; at each end they spread to the pads (escape straight out of the part, then 45
degrees in). The shorter track then gets small bumps until both lengths agree within 'tol'. Every new item is checked against
the board's obstacles here; DRC checks again afterwards. The board is saved in place; the report lists per pair and segment:
layers, both lengths, mismatch, layer changes."""
import sys, os, json, math, heapq, re
BRD, JOBS = sys.argv[1], sys.argv[2]; REP = sys.argv[3] if len(sys.argv) > 3 else BRD + ".pairs.json"
_src = open(__file__.replace("pairs.py", "maze.py")).read().split("def route(")[0]
sys.argv = ["maze.py", BRD, JOBS]; exec(compile(_src, "maze_header", "exec"))
W_T, S, VS = 0.15, 0.4, 0.8                                           # track width, track centre distance, via-pair centre distance
R_C0 = S / 2 + W_T / 2 + CLR + MARGIN                                 # corridor radius around the centre line; + job 'gap' (room for tuning bumps)
R_C = R_C0
R_V = VS / 2 + VD / 2 + CLR + MARGIN                                  # clear disc for a via pair (all layers)
GROUND_REF = [0, 1, 3, 4]                                             # F, In2, In5, B (index into LNAME); In3 sits beside the split In4
VIACOST = 300                                                         # grid steps (0.1 mm): 30 mm of track
def obstacles_near(x0, y0, x1, y1):
    out, seen = [], set()
    for cx in range(int(x0 // CELL), int(x1 // CELL) + 1):
        for cy in range(int(y0 // CELL), int(y1 // CELL) + 1):
            for o in grid.get((cx, cy), ()):
                if id(o) not in seen: seen.add(id(o)); out.append(o)
    return out
def extra(o):                                                          # the obstacle's own class wants more than 0.15 mm
    e = 0.0
    if HCN2.search(o[0]): e += 0.06
    if not o[0] and o[4] == "v": e += 0.1
    if o[4] == "t" and ANALOG.search(o[0]): e += 0.06
    return e
def clear_pt(x, y, r, layers, own, obs):
    for o in obs:
        if o[0] in own: continue
        if o[1] is not None and o[1] not in layers: continue
        if dist(o, x, y) < r + extra(o): return False
    return True
def seg_clear(ax, ay, bx, by, r, layer, own, obs):
    n = max(1, int(math.hypot(bx - ax, by - ay) / 0.05))
    return all(clear_pt(ax + (bx - ax) * k / n, ay + (by - ay) * k / n, r, (layer,), own, obs) for k in range(n + 1))
def zone_block(layer, own, X0, Y0, W, H, blk):
    if LNAME[layer] not in ("F.Cu", "B.Cu"): return
    for z in OUTZ:
        if z.GetNetname() in own or z.GetLayer() != LID[layer]: continue
        zb = z.GetBoundingBox(); ol = z.Outline(); m = R_C + 0.05
        for j in range(max(0, int((MM(zb.GetTop()) - m - Y0) / G)), min(H, int((MM(zb.GetBottom()) + m - Y0) / G) + 2)):
            for i in range(max(0, int((MM(zb.GetLeft()) - m - X0) / G)), min(W, int((MM(zb.GetRight()) + m - X0) / G) + 2)):
                if ol.Collide(pcbnew.VECTOR2I(mm(X0 + i * G), mm(Y0 + j * G)), mm(m)): blk[j * W + i] = 1
# ---------------------------------------------------------------- ends
fp = {f.GetReference(): f for f in board.GetFootprints()}
def pads_of(ref, net): return [p for p in fp[ref].Pads() if p.GetNetname() == net]
def end_of(ref, p, n, toward, ext=0.0):
    """(P point, N point, escape unit vector, layers, P pad-exit point, N pad-exit point)"""
    if ref == "stub": return stub_end(p, n, toward)
    pp = min(pads_of(ref, p), key=lambda q: math.hypot(MM(q.GetPosition().x) - toward[0], MM(q.GetPosition().y) - toward[1]))
    nn = min(pads_of(ref, n), key=lambda q: math.hypot(MM(q.GetPosition().x) - toward[0], MM(q.GetPosition().y) - toward[1]))
    P = (MM(pp.GetPosition().x), MM(pp.GetPosition().y)); N = (MM(nn.GetPosition().x), MM(nn.GetPosition().y))
    th = pp.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
    mx, my = (P[0] + N[0]) / 2, (P[1] + N[1]) / 2; dx, dy = N[0] - P[0], N[1] - P[1]
    px, py = (-dy, dx) if abs(dx) + abs(dy) > 1e-6 else (1, 0)          # perpendicular to the pad pair
    if abs(px) >= abs(py): ex, ey = (1.0 if px > 0 else -1.0), 0.0
    else: ex, ey = 0.0, (1.0 if py > 0 else -1.0)
    c = fp[ref].GetPosition(); cx, cy = MM(c.x), MM(c.y)
    if th: ref_x, ref_y = toward                                       # through-hole jack: leave towards the other end
    else: ref_x, ref_y = mx + (mx - cx), my + (my - cy)                # SMD: leave away from the part's centre
    if (ref_x - mx) * ex + (ref_y - my) * ey < 0: ex, ey = -ex, -ey
    if th: lay = GROUND_REF
    else: lay = [0] if pp.IsOnLayer(pcbnew.F_Cu) else [4]
    def exitpt(q, X):
        bb = q.GetBoundingBox(); half = (MM(bb.GetWidth()) if abs(ex) > 0.5 else MM(bb.GetHeight())) / 2
        d = 0.0 if th else half + 0.05 + ext                          # ext: run straight past the ground via of a pin between the pair
        return (X[0] + ex * d, X[1] + ey * d)
    return P, N, (ex, ey), lay, exitpt(pp, P), exitpt(nn, N)
def stub_end(p, n, toward):
    """the hanging end of the copper already on each net (left at the box edge by the rip)"""
    def hang(net):
        pts = collections.Counter(); segs = {}
        for t in board.GetTracks():
            if t.GetNetname() != net: continue
            if t.Type() == pcbnew.PCB_VIA_T: pts[(round(MM(t.GetPosition().x), 3), round(MM(t.GetPosition().y), 3))] += 2; continue
            for a, z in ((t.GetStart(), t.GetEnd()), (t.GetEnd(), t.GetStart())):
                k = (round(MM(a.x), 3), round(MM(a.y), 3)); pts[k] += 1; segs[k] = (t, (MM(z.x), MM(z.y)))
        for q in board.GetPads():
            if q.GetNetname() == net: pts[(round(MM(q.GetPosition().x), 3), round(MM(q.GetPosition().y), 3))] += 2
        ends = [(k, segs[k][0].GetLayer()) for k, v in pts.items() if v == 1 and k in segs]
        vias = {(round(MM(t.GetPosition().x), 3), round(MM(t.GetPosition().y), 3)) for t in board.GetTracks() if t.GetNetname() == net and t.Type() == pcbnew.PCB_VIA_T}
        ends += [(k, None) for k in vias if pts[k] == 3 and k in segs]           # via + exactly one track
        k, lay = min(ends, key=lambda e: math.hypot(e[0][0] - toward[0], e[0][1] - toward[1])); t, other = segs[k]
        d = math.hypot(k[0] - other[0], k[1] - other[1]) or 1
        return k, ((k[0] - other[0]) / d, (k[1] - other[1]) / d), (LI[lay] if lay is not None and lay in LI else None)
    (P, e1, l1), (N, e2, l2) = hang(p), hang(n)
    ex, ey = (e1[0] + e2[0]) / 2, (e1[1] + e2[1]) / 2; d = math.hypot(ex, ey) or 1
    if l1 is None or l2 is None or l1 != l2: return P, N, (ex / d, ey / d), GROUND_REF, P, N        # via ends: any layer
    return P, N, (ex / d, ey / d), [l1], P, N
# ---------------------------------------------------------------- centre line search
DIRS = ((1, 0, 1), (1, 1, 1.4142), (0, 1, 1), (-1, 1, 1.4142), (-1, 0, 1), (-1, -1, 1.4142), (0, -1, 1), (1, -1, 1.4142))
def search(own, ca, cb, la, lb, allow_vias, ea, eb):
    xs, ys = (ca[0], cb[0]), (ca[1], cb[1]); PADG = 12.0
    X0, Y0 = max(EX0, min(xs) - PADG), max(EY0, min(ys) - PADG); X0 += (ca[0] - X0) % G; Y0 += (ca[1] - Y0) % G
    X1, Y1 = min(EX1, max(xs) + PADG), min(EY1, max(ys) + PADG); W, H = int((X1 - X0) / G) + 1, int((Y1 - Y0) / G) + 1
    obs = [o for o in obstacles_near(X0 - 2, Y0 - 2, X1 + 2, Y1 + 2) if o[0] not in own and id(o) not in dead]
    lays = sorted(set(GROUND_REF) | set(la) | set(lb)) if allow_vias else sorted(set(la) & set(lb))
    if not lays: return None
    blk = {l: bytearray(W * H) for l in lays}; vok = bytearray(W * H)
    for o in obs:
        k, d = o[2], o[3]; ex = extra(o)
        if k == "c": bx0, by0, bx1, by1 = d[0] - d[2], d[1] - d[2], d[0] + d[2], d[1] + d[2]
        elif k == "r": bx0, by0, bx1, by1 = d
        else: bx0, by0, bx1, by1 = min(d[0], d[2]) - d[4], min(d[1], d[3]) - d[4], max(d[0], d[2]) + d[4], max(d[1], d[3]) + d[4]
        rm = max(R_C, R_V) + ex
        for j in range(max(0, int((by0 - rm - Y0) / G)), min(H - 1, int((by1 + rm - Y0) / G) + 1) + 1):
            for i in range(max(0, int((bx0 - rm - X0) / G)), min(W - 1, int((bx1 + rm - X0) / G) + 1) + 1):
                dd = dist(o, X0 + i * G, Y0 + j * G) - ex
                if dd < R_V: vok[j * W + i] = 1
                if dd < R_C:
                    for l in ([o[1]] if o[1] is not None else lays):
                        if l in blk: blk[l][j * W + i] = 1
    for l in lays: zone_block(l, own, X0, Y0, W, H, blk[l])
    cell = lambda x, y: (min(W - 1, max(0, round((x - X0) / G))), min(H - 1, max(0, round((y - Y0) / G))))
    (ai, aj), (bi, bj) = cell(*ca), cell(*cb)
    for (ci, cj) in ((ai, aj), (bi, bj)):                              # the escape point itself was checked when the ends were built
        for j in range(max(0, cj - 3), min(H, cj + 4)):
            for i in range(max(0, ci - 3), min(W, ci + 4)):
                for l in lays: blk[l][j * W + i] = 0
    goals = {(l, bj * W + bi) for l in lb if l in blk}
    d0 = max(range(8), key=lambda k: DIRS[k][0] * ea[0] + DIRS[k][1] * ea[1])          # leave the pads straight out
    arrive_ok = lambda di: DIRS[di][0] * eb[0] + DIRS[di][1] * eb[1] < -0.1             # and arrive heading into them
    pq, best, prev = [], {}, {}
    for l in la:
        if l in blk: s = (l, aj * W + ai, d0); best[s] = 0; heapq.heappush(pq, (0, 0, s))
    h = lambda i, j: math.hypot(i - bi, j - bj); end = None; pops = 0
    while pq:
        f, g, s = heapq.heappop(pq)
        if g > best.get(s, 1e18): continue
        pops += 1
        if pops > 8000000: break
        l, c, dprev = s
        if (l, c) in goals and arrive_ok(dprev): end = s; break
        j, i = divmod(c, W)
        near_a = (i - ai) ** 2 + (j - aj) ** 2 < 49; near_b = (i - bi) ** 2 + (j - bj) ** 2 < 49
        for di, (dx, dy, cost) in enumerate(DIRS):
            if dprev >= 0 and (di - dprev) % 8 in (3, 4, 5): continue    # no sharp turns (90 degrees max, as two 45s)
            if near_a and di != d0: continue                             # first 0.7 mm straight out of the pads
            if near_b and not ((dx * eb[0] + dy * eb[1]) < -0.99 * math.hypot(dx, dy)) and (i - bi) ** 2 + (j - bj) ** 2 < 49 and l in lb: continue   # last 0.7 mm straight in
            ni, nj = i + dx, j + dy
            if not (0 <= ni < W and 0 <= nj < H): continue
            n = nj * W + ni
            if blk[l][n]: continue
            turn = 0 if dprev < 0 or di == dprev else (3 if (di - dprev) % 8 in (1, 7) else 12)
            ns = (l, n, di); ng = g + cost + turn
            if ng < best.get(ns, 1e18): best[ns] = ng; prev[ns] = s; heapq.heappush(pq, (ng + 1.3 * h(ni, nj), ng, ns))
        if allow_vias and not vok[c] and dprev >= 0 and (i - ai) ** 2 + (j - aj) ** 2 > 144 and (i - bi) ** 2 + (j - bj) ** 2 > 144:   # no via pair within 1.2 mm of an end
            for l2 in lays:
                if l2 != l and not blk[l2][c]:
                    ns = (l2, c, dprev); ng = g + VIACOST
                    if ng < best.get(ns, 1e18): best[ns] = ng; prev[ns] = s; heapq.heappush(pq, (ng + h(i, j), ng, ns))
    if not end:
        if os.environ.get("PDEBUG"):
            cl = min(best, key=lambda s: math.hypot(s[1] % W - bi, s[1] // W - bj)) if best else None
            print("  search fail: pops", pops, "layers", lays, "allow", allow_vias, "closest", cl and (LNAME[cl[0]], round(X0 + (cl[1] % W) * G, 2), round(Y0 + (cl[1] // W) * G, 2)),
                  "start blocked", [blk[l][aj * W + ai] for l in lays], "goal", (round(cb[0], 2), round(cb[1], 2)), "start", (round(ca[0], 2), round(ca[1], 2)), flush=True)
        return None
    path = [end]
    while path[-1] in prev: path.append(prev[path[-1]])
    path.reverse()
    pts = [(l, X0 + (c % W) * G, Y0 + (c // W) * G) for l, c, _ in path]
    out = []                                                           # runs: [(layer, [(x, y), ...]), ...] split at layer changes
    for l, x, y in pts:
        if not out or out[-1][0] != l: out.append((l, []))
        if not out[-1][1] or out[-1][1][-1] != (x, y): out[-1][1].append((x, y))
    for k in range(1, len(out)):                                       # the via cell belongs to both runs
        if out[k][1][0] != out[k - 1][1][-1]: out[k][1].insert(0, out[k - 1][1][-1])
    return out
def simplify(pl):
    keep = [pl[0]]
    for k in range(1, len(pl) - 1):
        (x0, y0), (x1, y1), (x2, y2) = keep[-1], pl[k], pl[k + 1]
        if abs((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) > 1e-9: keep.append(pl[k])
    keep.append(pl[-1]); return keep
def offset(pl, d):
    """polyline pl offset by d to the left (+) / right (-) of its direction, mitred corners"""
    out = []
    for k, (x, y) in enumerate(pl):
        dirs = []
        if k > 0: dirs.append((x - pl[k - 1][0], y - pl[k - 1][1]))
        if k < len(pl) - 1: dirs.append((pl[k + 1][0] - x, pl[k + 1][1] - y))
        ns = []
        for dx, dy in dirs:
            L = math.hypot(dx, dy); ns.append((-dy / L, dx / L))
        nx, ny = sum(n[0] for n in ns) / len(ns), sum(n[1] for n in ns) / len(ns); L = math.hypot(nx, ny)
        nx, ny = nx / L, ny / L; c = nx * ns[0][0] + ny * ns[0][1]
        out.append((x + nx * d / c, y + ny * d / c))
    return out
def plen(pl): return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pl, pl[1:]))
# ---------------------------------------------------------------- one pair segment
report = []
def build(job):
    global R_C
    p, n, tol = job["p"], job["n"], job.get("tol", 0.5); own = {p, n}; R_C = R_C0 + job.get("gap", 0.25)
    ca_ref = fp[job["a"]].GetPosition() if job["a"] != "stub" else None
    cb_ref = fp[job["b"]].GetPosition() if job["b"] != "stub" else None
    ta = (MM(cb_ref.x), MM(cb_ref.y)) if cb_ref else tuple(job["bxy"]); tb = (MM(ca_ref.x), MM(ca_ref.y)) if ca_ref else tuple(job["axy"])
    A = end_of(job["a"], p, n, ta, job.get("a_ext", 0.0)); B = end_of(job["b"], p, n, tb, job.get("b_ext", 0.0))
    def side(E, dx, dy):
        P, N = E[0], E[1]; mx, my = (P[0] + N[0]) / 2, (P[1] + N[1]) / 2
        return 1 if (dx * (P[1] - my) - dy * (P[0] - mx)) > 0 else -1     # +1: P lies on the (-dy, dx) side = offset() positive side
    swap = side(A, *A[2]) != side(B, -B[2][0], -B[2][1])              # pin order differs: N crosses under P near end B
    def start(E, extra=0.0):
        P, N, (ex, ey), lay, Pe, Ne = E; sp = math.hypot(Pe[0] - Ne[0], Pe[1] - Ne[1])
        d = 0.25 + max(0.0, sp - S) / 2 + extra                         # room for the 45-degree convergence (and a crossover)
        mx, my = (Pe[0] + Ne[0]) / 2 + ex * d, (Pe[1] + Ne[1]) / 2 + ey * d
        return (round(mx / G) * G if False else mx, my), lay
    ca, la = start(A, 0.6 if job.get("a_tee") else 0.0); cb, lb = start(B, 2.2 if swap else 0.0)
    if job.get("a_tee"): la = [1, 3]                                    # In2 / In5: the first leg owns the pad layer here
    res = None
    for allow in (False, True):
        res = search(own, ca, cb, la, lb, allow, A[2], B[2])
        if res: break
    if not res: return {"pair": p[:-1] if p[-1] in "PN" else p, "a": job["a"], "b": job["b"], "ok": False}
    # the grid start is snapped: start the centre line exactly at ca / cb
    res[0][1][0] = ca; res[-1][1][-1] = cb
    runs = [(l, simplify(pl)) for l, pl in res]
    # which side is P? at end A: P lies to the left of the first direction if cross > 0
    side_p = side(A, *A[2])                                            # departure is straight out along A's escape direction
    tracks = {p: [], n: []}; vias = []; gvias = []
    for k, (l, pl) in enumerate(runs):
        for net, sd in ((p, side_p), (n, -side_p)):
            o = offset(pl, sd * S / 2) if len(pl) > 1 else pl
            tracks[net].append((l, o))
        if k > 0:                                                      # layer change at pl[0]: via pair across the direction, ground via beside
            x, y = pl[0]; pv = runs[k - 1][1]; dx, dy = (x - pv[-2][0], y - pv[-2][1]) if len(pv) > 1 else (pl[1][0] - x, pl[1][1] - y)
            L = math.hypot(dx, dy); nx, ny = -dy / L, dx / L                # across the incoming direction (the previous run ends square to it)
            vias += [(p, x + nx * side_p * VS / 2, y + ny * side_p * VS / 2), (n, x - nx * side_p * VS / 2, y - ny * side_p * VS / 2)]
            gvias.append((x, y, nx, ny))
    # stitch: pad -> exit -> run start ; runs joined through their via ; run end -> exit -> pad
    def full(net, E_a, E_b, is_p):
        segs = []; P_a = E_a[0] if is_p else E_a[1]; X_a = E_a[4] if is_p else E_a[5]
        P_b = E_b[0] if is_p else E_b[1]; X_b = E_b[4] if is_p else E_b[5]
        rr = tracks[net]; hop = swap and not is_p
        tail = [] if hop else [X_b, P_b]
        first = [P_a, X_a] + rr[0][1]
        if TEE:                                                         # pad layer: pad -> exit -> tee via; then the run from the via
            tv = next(v for v in vias_x if v[0] == net); segs.append((PADL_A, [P_a, X_a, (tv[1], tv[2])])); first = [(tv[1], tv[2])] + rr[0][1]
        if len(rr) == 1: segs.append((rr[0][0], first + tail))
        else:
            segs.append((rr[0][0], first))
            vi = [v for v in vias if v[0] == net]
            for k in range(1, len(rr)):
                vx, vy = vi[k - 1][1], vi[k - 1][2]
                segs[-1][1].append((vx, vy))
                body = [(vx, vy)] + rr[k][1] + (tail if k == len(rr) - 1 else [])
                segs.append((rr[k][0], body))
        if hop:                                                        # crossover: via out to the side, under the partner, via up at the pad
            segs[-1][1].append(XO[0]); segs.append((XO[2], [XO[0], XO[1]] if XO[1] != X_b else [XO[0], X_b, P_b]))
            if XO[1] != X_b: segs.append((XO[3], [XO[1], X_b, P_b]))
        return segs
    XO = None
    if swap:
        lrun = runs[-1][0]; qn = tracks[n][-1][1][-1]; cz = runs[-1][1][-1]
        ox, oy = qn[0] - cz[0], qn[1] - cz[1]; L = math.hypot(ox, oy) or 1; ox, oy = ox / L, oy / L
        th_b = B[3] == GROUND_REF; padl = None if th_b else B[3][0]
        obs_x = obstacles_near(min(qn[0], B[5][0]) - 4, min(qn[1], B[5][1]) - 4, max(qn[0], B[5][0]) + 4, max(qn[1], B[5][1]) + 4)
        rv = VD / 2 + CLR + MARGIN
        for off1 in (0.45, 0.7, 1.0):
            for off2 in (0.6, 0.9, 1.2, 1.5):
                v1 = (qn[0] + ox * off1, qn[1] + oy * off1)
                v2 = B[5] if th_b else (B[5][0] + B[2][0] * off2, B[5][1] + B[2][1] * off2)
                if not clear_pt(*v1, rv, range(NL), own, obs_x) or (not th_b and not clear_pt(*v2, rv, range(NL), own, obs_x)): continue
                for l2 in (1, 3, 0, 4):
                    if l2 == lrun or l2 == padl: continue
                    if seg_clear(*v1, *v2, W_T / 2 + CLR + MARGIN, l2, own, obs_x): XO = (v1, v2, l2, padl if padl is not None else l2); break
                if XO: break
            if XO: break
        if XO is None: return {"pair": p[:-1] if p[-1] in "PN" else p, "a": job["a"], "b": job["b"], "ok": False, "why": "no room for the crossover at " + job["b"]}
        vias_x = [(n, *XO[0])] + ([] if th_b else [(n, *XO[1])]); gvias.append((XO[0][0], XO[0][1], ox, oy))
    else: vias_x = []
    TEE = bool(job.get("a_tee")); PADL_A = A[3][0] if A[3] != GROUND_REF else 0
    if TEE:
        x, y = ca; nx, ny = -A[2][1], A[2][0]
        vias_x = vias_x + [(p, x + nx * side_p * VS / 2, y + ny * side_p * VS / 2), (n, x - nx * side_p * VS / 2, y - ny * side_p * VS / 2)]
        gvias.append((x, y, nx, ny))
    out = {p: full(p, A, B, True), n: full(n, A, B, False)}
    for net in out: out[net] = [(l, [q for i, q in enumerate(pl) if i == 0 or math.hypot(q[0] - pl[i - 1][0], q[1] - pl[i - 1][1]) > 1e-4]) for l, pl in out[net]]
    lens = {net: sum(plen(pl) for _, pl in out[net]) for net in out}
    # length match: bumps on the shorter net's longest straight pieces, away from its partner
    short = min(lens, key=lens.get); need = abs(lens[p] - lens[n]); sd = (side_p if short == p else -side_p)
    obs_all = obstacles_near(min(ca[0], cb[0]) - 15, min(ca[1], cb[1]) - 15, max(ca[0], cb[0]) + 15, max(ca[1], cb[1]) + 15)
    tries = 0
    while need > tol * 0.6 and tries < 80:
        tries += 1; done = False
        for si, (l, pl) in enumerate(out[short]):
            cand = sorted(range(len(pl) - 1), key=lambda k: -math.hypot(pl[k + 1][0] - pl[k][0], pl[k + 1][1] - pl[k][1]))
            for k in cand:
                (x0, y0), (x1, y1) = pl[k], pl[k + 1]; L = math.hypot(x1 - x0, y1 - y0)
                if L < 1.6: continue
                ux, uy = (x1 - x0) / L, (y1 - y0) / L; nx, ny = -uy * sd, ux * sd    # outward = away from the partner
                hgt = min(max(0.12, job.get("gap", 0.25)), need / 2); bw = 0.45; a = L / 2 - bw / 2
                q0 = (x0 + ux * a, y0 + uy * a); q1 = (q0[0] + nx * hgt, q0[1] + ny * hgt)
                q2 = (q1[0] + ux * bw, q1[1] + uy * bw); q3 = (q0[0] + ux * bw, q0[1] + uy * bw)
                if not (seg_clear(*q0, *q1, W_T / 2 + CLR + MARGIN, l, own, obs_all) and seg_clear(*q1, *q2, W_T / 2 + CLR + MARGIN, l, own, obs_all)
                        and seg_clear(*q2, *q3, W_T / 2 + CLR + MARGIN, l, own, obs_all)): continue
                pl[k + 1:k + 1] = [q0, q1, q2, q3]; need -= 2 * hgt; done = True; break
            if done: break
        if not done: break
    lens = {net: sum(plen(pl) for _, pl in out[net]) for net in out}
    # final check of every new piece against the board's obstacles, then commit
    for net in out:
        for l, pl in out[net]:
            for a_, b_ in zip(pl, pl[1:]):
                if not seg_clear(*a_, *b_, W_T / 2 + CLR + 0.005, l, own, obs_all):
                    hit = min((o for o in obs_all if o[0] not in own and (o[1] is None or o[1] == l)), key=lambda o: dist(o, *a_) - extra(o))
                    return {"pair": p[:-1] if p[-1] in "PN" else p, "a": job["a"], "b": job["b"], "ok": False, "why": f"clearance at {a_[0]:.2f},{a_[1]:.2f} {LNAME[l]} near {hit[0] or 'hole'}"}
    newv = vias + vias_x                                                # the pair against itself: P items vs N items
    for v_net, vx, vy in newv:
        other = n if v_net == p else p
        for l, pl in out[other]:
            for a_, b_ in zip(pl, pl[1:]):
                if seg_clear(*a_, *b_, 0, l, set(), [(other, None, "c", (vx, vy, VD / 2 + W_T / 2 + CLR), "v")]) is False:
                    return {"pair": p[:-1] if p[-1] in "PN" else p, "a": job["a"], "b": job["b"], "ok": False, "why": f"own via {v_net} at {vx:.2f},{vy:.2f} touches the partner"}
    for net in out:
        ni = board.FindNet(net)
        for l, pl in out[net]:
            for a_, b_ in zip(pl, pl[1:]):
                t = pcbnew.PCB_TRACK(board); t.SetStart(pcbnew.VECTOR2I(mm(a_[0]), mm(a_[1]))); t.SetEnd(pcbnew.VECTOR2I(mm(b_[0]), mm(b_[1])))
                t.SetWidth(mm(W_T)); t.SetLayer(LID[l]); t.SetNet(ni); t.SetLocked(True); board.Add(t); add_seg(net, l, *a_, *b_, W_T, t)
    def addvia(net, x, y):
        v = pcbnew.PCB_VIA(board); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y))); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        try: v.SetWidth(pcbnew.F_Cu, mm(VD))
        except TypeError: v.SetWidth(mm(VD))
        v.SetDrill(mm(VDRILL)); v.SetNet(board.FindNet(net)); v.SetLocked(True); board.Add(v); add_via(net, x, y, VD)
    for net, x, y in vias + vias_x: addvia(net, x, y)
    ng = 0
    for x, y, nx, ny in gvias:                                         # ground via next to each via pair (return current changes plane with the pair)
        obs_g = obstacles_near(x - 3, y - 3, x + 3, y + 3)
        for d in (VS / 2 + 0.75, -(VS / 2 + 0.75), VS / 2 + 1.0, -(VS / 2 + 1.0)):
            gx, gy = x + nx * d, y + ny * d
            if clear_pt(gx, gy, VD / 2 + CLR + MARGIN, range(NL), {"GND"}, obs_g): addvia("GND", gx, gy); ng += 1; break
    layers = [LNAME[l] for l, _ in runs]
    return {"pair": p[:-1] if p[-1] in "PN" else p, "a": job["a"], "b": job["b"], "ok": True, "layers": layers, "len_p": round(lens[p], 2),
            "len_n": round(lens[n], 2), "mismatch": round(abs(lens[p] - lens[n]), 3), "tol": tol, "layer_changes": len(runs) - 1 + (2 if swap else 0) + (1 if TEE else 0), "crossover": swap, "tee": TEE, "ground_vias": ng}
jobs = json.load(open(JOBS))
for job in jobs:
    r = build(job); report.append(r); print(json.dumps(r), flush=True)
pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(BRD, board)
json.dump(report, open(REP, "w"), indent=1)
print("pairs routed:", sum(r["ok"] for r in report), "of", len(report))
