"""Remove hanging copper (DRC track_dangling / via_dangling items) until none is left, except on plane and high-current nets.
Only inside BOX (x0,y0,x1,y1), plus anywhere on the nets in ANY (copper left at moved parts), so routes that cross the box edge keep
their outside part as a stub to join. KiCad Python: trim.py board.kicad_pcb x0,y0,x1,y1 NET,NET,... [passes]"""
import sys, os, re, json, subprocess, pcbnew
BRD = os.path.abspath(sys.argv[1]); BOX = [float(v) for v in sys.argv[2].split(",")]; ANY = set(sys.argv[3].split(","))
N = 1; MM = pcbnew.ToMM          # one pass per process (a second LoadBoard breaks the SWIG types); loop in the shell
def inside(t):
    ps = [t.GetPosition()] if t.Type() == pcbnew.PCB_VIA_T else [t.GetStart(), t.GetEnd()]
    return all(BOX[0] <= MM(p.x) <= BOX[2] and BOX[1] <= MM(p.y) <= BOX[3] for p in ps)
KEEP = re.compile(r"^(GND|\+3V3|\+24V|VMOT|\+5V_CM5|VMOT.*|VIN_.*|B\w*_(SW|BST)|BRK_[RM]|HE\d_.*|\+24V_HTR)$")
tot = 0
for k in range(N):
    out = BRD.replace(".kicad_pcb", "_trim.json")
    subprocess.run(["/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", out, BRD], capture_output=True)
    ids = {i["uuid"] for v in json.load(open(out))["violations"] if v["type"] in ("track_dangling", "via_dangling") for i in v["items"]}
    b = pcbnew.LoadBoard(BRD); dead = [t for t in b.GetTracks() if t.m_Uuid.AsString() in ids and not KEEP.search(t.GetNetname()) and not t.IsLocked() and (inside(t) or t.GetNetname() in ANY)]
    for t in dead: b.Remove(t)
    tot += len(dead); print(f"pass {k + 1}: removed {len(dead)}", flush=True)
    if not dead: break
    pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(BRD, b)
print("trimmed:", tot)
