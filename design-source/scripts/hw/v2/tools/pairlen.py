"""Measured on the board, per fast pair: layers used, total track length of each net, mismatch, vias on each net, and whether the
two nets run side by side (share of P's length that has N within 0.45 mm centre distance). KiCad Python: pairlen.py board.kicad_pcb"""
import sys, re, math, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1]); MM = pcbnew.ToMM
PAIR = re.compile(r"^((CAM_D\d|DSI_D\d|DSI_C|HDMI_D\d|HDMI_CK|CAM_C)([PN])|(CM5_OTG|CM5_USB|HUB1|USBA\d|USBC|USBX|USB_MCU)_D([PM]))$")
L = collections.defaultdict(float); LAY = collections.defaultdict(set); V = collections.Counter(); SEG = collections.defaultdict(list)
for t in b.GetTracks():
    n = t.GetNetname(); m = PAIR.match(n)
    if not m: continue
    if t.Type() == pcbnew.PCB_VIA_T: V[n] += 1; continue
    a, z = (MM(t.GetStart().x), MM(t.GetStart().y)), (MM(t.GetEnd().x), MM(t.GetEnd().y))
    L[n] += math.hypot(z[0] - a[0], z[1] - a[1]); LAY[n].add(t.GetLayerName()); SEG[n].append((a, z, t.GetLayer()))
def d_pt_seg(p, a, z):
    vx, vy = z[0] - a[0], z[1] - a[1]; ll = vx * vx + vy * vy; u = 0 if ll == 0 else max(0, min(1, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / ll))
    return math.hypot(p[0] - a[0] - u * vx, p[1] - a[1] - u * vy)
def coupled(pn, nn):
    tot = cov = 0.0
    for a, z, l in SEG[pn]:
        k = max(1, int(math.hypot(z[0] - a[0], z[1] - a[1]) / 0.1))
        for i in range(k):
            p = (a[0] + (z[0] - a[0]) * (i + 0.5) / k, a[1] + (z[1] - a[1]) * (i + 0.5) / k); seg = math.hypot(z[0] - a[0], z[1] - a[1]) / k; tot += seg
            if any(l2 == l and d_pt_seg(p, a2, z2) < 0.45 for a2, z2, l2 in SEG[nn]): cov += seg
    return cov / tot if tot else 0
seen = set()
print(f"{'pair':12} {'layers':28} {'len P':>7} {'len N':>7} {'mismatch':>8} {'vias P/N':>8} {'side by side':>12}")
for n in sorted(L):
    m = PAIR.match(n); base = n[:-1]
    if base in seen: continue
    seen.add(base); pn, nn = (base + "P", base + "N") if m.group(3) else (base + "P", base + "M")
    print(f"{base:12} {','.join(sorted(LAY[pn] | LAY[nn])):28} {L[pn]:7.2f} {L[nn]:7.2f} {abs(L[pn] - L[nn]):8.3f} {V[pn]:>4}/{V[nn]:<3} {100 * coupled(pn, nn):11.0f}%")
