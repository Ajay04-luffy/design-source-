"""Phase 0 ingest cross-validation. Stdlib only; run: python3 scripts/phase0/inventory.py
Writes data/phase0/inventory.json; every mismatch becomes a finding (never fixed silently)."""
import collections, csv, glob, hashlib, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DS = os.path.join(ROOT, "design-source")
P = lambda *a: os.path.join(DS, *a)
findings = []


def finding(fid, sev, text, **ev):
    findings.append({"id": fid, "severity": sev, "text": text, "evidence": ev})


# ---------- minimal s-expression parser ----------
TOK = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def sexp(text):
    stack, cur = [], []
    for m in TOK.finditer(text):
        if m.group(1):
            stack.append(cur); cur = []
        elif m.group(2):
            done, cur = cur, stack.pop(); cur.append(done)
        elif m.group(3) is not None:
            cur.append(m.group(3).replace('\\"', '"').replace("\\\\", "\\"))
        else:
            cur.append(m.group(4))
    return cur[0]


def kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def kid(node, name):
    k = kids(node, name)
    return k[0] if k else None


def prop(node, name):
    for p in kids(node, "property"):
        if p[1] == name:
            return p[2]


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


# ---------- load sources ----------
ref = json.load(open(P("docs/schematic-reference/schematic-reference.json")))
partlist = {p["ref"]: p for p in json.load(open(P("hw/mainboard/partlist.json")))}
netlist_json = json.load(open(P("hw/mainboard/netlist.json")))

# md5s from meta.sources (board paths were renamed fallback/best16.* -> mainboard.*)
md5_rows = []
for label, s in ref["meta"]["sources"].items():
    rel = s["path"].replace("hw/v2/fallback/best16.", "hw/v2/mainboard.")
    cands = [P(rel), P("scripts", rel)]
    hit = next((c for c in cands if os.path.exists(c)), None)
    got = md5(hit) if hit else None
    md5_rows.append({"label": label, "path": s["path"], "found_at": hit and os.path.relpath(hit, DS),
                     "expected": s["md5"], "actual": got, "ok": got == s["md5"]})
    if not hit:
        finding("ING-MD5-MISSING", "info", f"meta.sources file not in repo: {s['path']}", label=label)
    elif got != s["md5"]:
        finding("ING-MD5", "high", f"md5 mismatch for {s['path']}", expected=s["md5"], actual=got)
    if rel != s["path"]:
        finding("ING-PATH", "info", f"{s['path']} is stored as {rel} (renamed; content checked by md5)")

# ---------- KiCad netlist export ----------
net = sexp(open(P("hw/mainboard/mainboard.net"), encoding="utf-8").read())
comps = {}
for c in kids(kid(net, "components"), "comp"):
    r = kid(c, "ref")[1]
    comps[r] = {"value": kid(c, "value")[1], "fp": (kid(c, "footprint") or [None, ""])[1],
                "sheet": kid(kid(c, "sheetpath"), "names")[1]}
net_nodes = {}
for n in kids(kid(net, "nets"), "net"):
    net_nodes[kid(n, "name")[1]] = sorted(f"{kid(x,'ref')[1]}.{kid(x,'pin')[1]}" for x in kids(n, "node"))
connected = {k: v for k, v in net_nodes.items() if len(v) >= 2}
pin_net = {node: name for name, nodes in net_nodes.items() for node in nodes}

# ---------- schematic sheets ----------
sch_syms = {}
for f in sorted(glob.glob(P("hw/mainboard/*.kicad_sch"))):
    s = sexp(open(f, encoding="utf-8").read())
    for sym in kids(s, "symbol"):
        r = prop(sym, "Reference")
        if r and not r.startswith("#"):
            sch_syms[r] = {"value": prop(sym, "Value"), "fp": prop(sym, "Footprint") or "",
                           "file": os.path.basename(f)}

# ---------- PCB ----------
pcb = sexp(open(P("hw/v2/mainboard.kicad_pcb"), encoding="utf-8").read())
pcb_fps, pcb_pad_net = {}, {}
for fp in kids(pcb, "footprint"):
    r = prop(fp, "Reference")
    pcb_fps[r] = {"value": prop(fp, "Value"), "fp": fp[1]}
    for pad in kids(fp, "pad"):
        n = kid(pad, "net")
        # KiCad 10 pads carry (net "name"); older carry (net <code> "name")
        pcb_pad_net[f"{r}.{pad[1]}"] = n[-1] if n else None
pcb_stackup = kid(kid(pcb, "setup") or [], "stackup")

# ---------- cross-checks ----------
def cmp_sets(fid, a_name, a, b_name, b, sev="high"):
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    if only_a or only_b:
        finding(fid, sev, f"refdes sets differ: {a_name} vs {b_name}",
                **{f"only_{a_name}": only_a[:50], f"only_{b_name}": only_b[:50]})
    return only_a, only_b


cmp_sets("ING-REF-NET-PL", "net", comps, "partlist", partlist)
cmp_sets("ING-REF-NET-SCH", "net", comps, "sch", sch_syms)
cmp_sets("ING-REF-NET-REFJSON", "net", comps, "refjson", ref["parts"])
_, pcb_only = cmp_sets("ING-REF-NET-PCB", "net", comps, "pcb", pcb_fps, sev="info")

for r, c in comps.items():
    for src_name, src, vkey, fkey in (("partlist", partlist, "value", "fp"), ("sch", sch_syms, "value", "fp"),
                                       ("pcb", pcb_fps, "value", "fp")):
        s = src.get(r)
        if not s:
            continue
        if s[vkey] != c["value"]:
            finding("ING-VALUE", "high", f"{r} value differs net vs {src_name}", net=c["value"], other=s[vkey])
        if s[fkey].split(":")[-1] != c["fp"].split(":")[-1]:
            finding("ING-FOOTPRINT", "high", f"{r} footprint differs net vs {src_name}", net=c["fp"], other=s[fkey])
    rj = ref["parts"].get(r)
    pl = partlist.get(r)
    if rj and pl:
        for k in ("LCSC", "MPN"):
            if (rj["fields"].get(k) or "") != (pl.get(k.lower()) or ""):
                finding("ING-FIELD", "medium", f"{r} {k} differs refjson vs partlist",
                        refjson=rj["fields"].get(k), partlist=pl.get(k.lower()))

# partlist pin->net vs KiCad netlist (unconnected-(...) single-pin nets are the KiCad name for NC pins)
pin_mismatch = []
for r, p in partlist.items():
    for pin, n in (p.get("pins") or {}).items():
        got = pin_net.get(f"{r}.{pin}")
        if got != n and not (got and got.startswith("unconnected-") and not n):
            pin_mismatch.append((f"{r}.{pin}", n, got))
if pin_mismatch:
    finding("ING-PINMAP", "high", f"{len(pin_mismatch)} partlist pin->net entries differ from mainboard.net",
            sample=pin_mismatch[:30])

# netlist.json (connected nets, includes #FLG/#PWR virtual pins) vs KiCad export
nj = {k: sorted(x for x in v if not x.startswith("#")) for k, v in netlist_json.items()}
nk = {k: v for k, v in connected.items()}
diff_names = sorted(set(nj) ^ set(nk))
diff_members = sorted(k for k in set(nj) & set(nk) if nj[k] != nk[k])
if diff_names or diff_members:
    finding("ING-NETS", "high", "netlist.json and mainboard.net disagree",
            name_diff=diff_names[:40], member_diff=diff_members[:40])

# PCB pad nets vs schematic nets (NC pins: PCB has no net, sch has unconnected-(...) -> expected)
pad_conf = []
for node, n in pin_net.items():
    if node not in pcb_pad_net:
        continue
    pn = pcb_pad_net[node]
    if pn != n and not (n.startswith("unconnected-") and not pn):
        pad_conf.append((node, n, pn))
if pad_conf:
    finding("ING-PCB-NET", "high", f"{len(pad_conf)} PCB pad nets differ from schematic", sample=pad_conf[:40])
nc_pads = sorted(node for node, n in pin_net.items() if n.startswith("unconnected-") and node in pcb_pad_net)

# counts vs meta.counts
mc = ref["meta"]["counts"]
counts = {"parts": len(comps), "nets": len(net_nodes), "connected_nets": len(connected), "sheets": len(net and kids(kid(net, "design"), "sheet")),
          "checks": len(ref["checks"]), "board_open_links": len(ref["board"]["open_links"]),
          "pins": sum(len(v) for v in net_nodes.values()), "connected_pins": sum(len(v) for v in connected.values())}
for k, v in counts.items():
    if k in mc and mc[k] != v:
        finding("ING-COUNT", "medium", f"count {k}: reference says {mc[k]}, recomputed {v}")

# ---------- datasheets ----------
idx = list(csv.DictReader(open(P("docs/datasheets/INDEX.csv"), encoding="utf-8")))
pdfs = {os.path.basename(f) for f in glob.glob(P("docs/datasheets/*.pdf"))}
idx_files = {r["file"] for r in idx if r["file"] and "MISSING" not in r["check"]}
missing_rows = [r for r in idx if "MISSING" in r["check"] or not r["file"]]
if pdfs ^ idx_files:
    finding("ING-DS-INDEX", "medium", "datasheet PDFs and INDEX.csv disagree",
            only_disk=sorted(pdfs - idx_files), only_index=sorted(idx_files - pdfs))
check_kinds = collections.Counter("exact" if "exact" in r["check"] else "series" if "series" in r["check"] else
                                  "missing" if "MISSING" in r["check"] else r["check"] for r in idx)

# ---------- sourcing lock ----------
lock = list(csv.DictReader(open(P(".pcba-workflow/sourcing-lock.csv"), encoding="utf-8")))
lock_status = collections.Counter(r["status"] for r in lock)
no_url = [r["reference"] for r in lock if not r["datasheet_url"].strip()]
if no_url:
    finding("ING-LOCK-URL", "medium", f"{len(no_url)} sourcing rows without datasheet_url", refs=no_url)
review_rows = [{"refs": r["reference"], "mpn": r["mpn"], "lifecycle": r["lifecycle"],
                "evidence": r["evidence_url"][:300]} for r in lock if r["status"] != "PASS"]

out = {
    "md5": md5_rows, "counts": counts, "meta_counts": mc,
    "pcb": {"footprints": len(pcb_fps), "pcb_only_refs": pcb_only, "has_stackup": pcb_stackup is not None,
            "nc_pads": len(nc_pads)},
    "schematic_symbols": len(sch_syms),
    "datasheets": {"pdfs": len(pdfs), "index_rows": len(idx), "check_kinds": check_kinds,
                   "missing": [{"ref": r["reference"], "mpn": r["mpn"]} for r in missing_rows]},
    "sourcing": {"rows": len(lock), "status": lock_status, "review_rows": review_rows},
    "checks_by_type": collections.Counter(c["type"] for c in ref["checks"]),
    "findings": findings,
}
os.makedirs(os.path.join(ROOT, "data/phase0"), exist_ok=True)
json.dump(out, open(os.path.join(ROOT, "data/phase0/inventory.json"), "w"), indent=1, default=str)

# self-check: the numbers the README / prompt promise
assert counts["parts"] == 1179 and counts["connected_nets"] == 802 and counts["checks"] == 111, counts
assert len(pcb_fps) == 1187 and sorted(pcb_only) == [f"H{i}" for i in range(1, 9)], pcb_only
print(json.dumps({k: out[k] for k in ("counts", "pcb", "schematic_symbols")}, default=str))
print("datasheets", out["datasheets"]["pdfs"], dict(check_kinds), "sourcing", dict(lock_status))
print(f"{len(findings)} findings:", collections.Counter(f["id"] for f in findings))
