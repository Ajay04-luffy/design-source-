"""Cross-validate the design sources (ported from scripts/phase0/inventory.py). Every mismatch is a finding."""
import csv
import glob
import hashlib
import os

from app.ingest import kicad


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def board_path(rel):
    # schematic-reference.json records the board as hw/v2/fallback/best16.*; the package stores it as hw/v2/mainboard.*
    return rel.replace("hw/v2/fallback/best16.", "hw/v2/mainboard.")


def validate(root, ref, partlist, netlist_json):
    """root = design-source folder. Returns (findings, facts)."""
    P = lambda *a: os.path.join(root, *a)
    findings = []

    def finding(fid, sev, text, **ev):
        findings.append({"id": fid, "severity": sev, "title": text, "detail": ev})

    md5_rows = []
    for label, s in ref["meta"]["sources"].items():
        rel = board_path(s["path"])
        hit = next((c for c in (P(rel), P("scripts", rel)) if os.path.exists(c)), None)
        got = md5(hit) if hit else None
        md5_rows.append({"label": label, "path": s["path"], "expected": s["md5"], "actual": got, "ok": got == s["md5"]})
        if not hit:
            finding("ING-MD5-MISSING", "info", f"meta.sources file not in the package: {s['path']}")
        elif got != s["md5"]:
            finding("ING-MD5", "high", f"md5 mismatch for {s['path']}", expected=s["md5"], actual=got)
        if rel != s["path"]:
            finding("ING-PATH", "info", f"{s['path']} is stored as {rel} (renamed; same content by md5)")

    comps, net_nodes, sheets = kicad.parse_netlist(P("hw/mainboard/mainboard.net"))
    connected = {k: v for k, v in net_nodes.items() if len(v) >= 2}
    pin_net = {node: name for name, nodes in net_nodes.items() for node in nodes}
    sch = kicad.parse_schematics(P("hw/mainboard"))
    pcb_fps, pcb_pad_net, has_stackup = kicad.parse_pcb(P("hw/v2/mainboard.kicad_pcb"))

    def cmp_sets(fid, an, a, bn, b, sev="high"):
        only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
        if only_a or only_b:
            finding(fid, sev, f"refdes sets differ: {an} vs {bn}", **{f"only_{an}": only_a[:50], f"only_{bn}": only_b[:50]})
        return only_b

    cmp_sets("ING-REF-PL", "net", comps, "partlist", partlist)
    cmp_sets("ING-REF-SCH", "net", comps, "sch", sch)
    cmp_sets("ING-REF-REFJSON", "net", comps, "refjson", ref["parts"])
    pcb_only = cmp_sets("ING-REF-PCB", "net", comps, "pcb", pcb_fps, sev="info")
    if pcb_only == [f"H{i}" for i in range(1, 9)]:
        findings.pop()  # the 8 mounting holes exist only on the PCB by design

    for r, c in comps.items():
        for name, src in (("partlist", {k: {"value": v["value"], "fp": v["fp"]} for k, v in partlist.items()}),
                          ("sch", sch), ("pcb", pcb_fps)):
            s = src.get(r)
            if not s:
                continue
            if s["value"] != c["value"]:
                finding("ING-VALUE", "high", f"{r} value differs net vs {name}", net=c["value"], other=s["value"])
            if s["fp"].split(":")[-1] != c["fp"].split(":")[-1]:
                finding("ING-FOOTPRINT", "high", f"{r} footprint differs net vs {name}", net=c["fp"], other=s["fp"])
        rj, pl = ref["parts"].get(r), partlist.get(r)
        if rj and pl:
            for k in ("LCSC", "MPN"):
                if (rj["fields"].get(k) or "") != (pl.get(k.lower()) or ""):
                    finding("ING-FIELD", "medium", f"{r} {k} differs refjson vs partlist",
                            refjson=rj["fields"].get(k), partlist=pl.get(k.lower()))

    bad = []
    for r, p in partlist.items():
        for pin, n in (p.get("pins") or {}).items():
            got = pin_net.get(f"{r}.{pin}")
            if got != n and not (got and got.startswith("unconnected-") and not n):
                bad.append((f"{r}.{pin}", n, got))
    if bad:
        finding("ING-PINMAP", "high", f"{len(bad)} partlist pin->net entries differ from mainboard.net", sample=bad[:30])

    nj = {k: sorted(x for x in v if not x.startswith("#")) for k, v in netlist_json.items()}
    names = sorted(set(nj) ^ set(connected))
    members = sorted(k for k in set(nj) & set(connected) if nj[k] != connected[k])
    if names or members:
        finding("ING-NETS", "high", "netlist.json and mainboard.net disagree", name_diff=names[:40], member_diff=members[:40])

    conf = [(node, n, pcb_pad_net[node]) for node, n in pin_net.items() if node in pcb_pad_net
            and pcb_pad_net[node] != n and not (n.startswith("unconnected-") and not pcb_pad_net[node])]
    if conf:
        finding("ING-PCB-NET", "high", f"{len(conf)} PCB pad nets differ from the schematic", sample=conf[:40])

    counts = {"parts": len(comps), "nets": len(net_nodes), "connected_nets": len(connected), "sheets": len(sheets),
              "checks": len(ref["checks"]), "board_open_links": len(ref["board"]["open_links"]),
              "pins": sum(map(len, net_nodes.values())), "connected_pins": sum(map(len, connected.values())),
              "footprints": len(pcb_fps), "schematic_symbols": len(sch)}
    for k, v in counts.items():
        if k in ref["meta"]["counts"] and ref["meta"]["counts"][k] != v:
            finding("ING-COUNT", "medium", f"count {k}: reference says {ref['meta']['counts'][k]}, recomputed {v}")

    idx = list(csv.DictReader(open(P("docs/datasheets/INDEX.csv"), encoding="utf-8")))
    pdfs = {os.path.basename(f) for f in glob.glob(P("docs/datasheets/*.pdf"))}
    idx_files = {r["file"] for r in idx if r["file"] and "MISSING" not in r["check"]}
    if pdfs ^ idx_files:
        finding("ING-DS-INDEX", "medium", "datasheet PDFs and INDEX.csv disagree",
                only_disk=sorted(pdfs - idx_files), only_index=sorted(idx_files - pdfs))

    facts = {"md5": md5_rows, "counts": counts, "has_stackup": has_stackup, "sheets": sheets,
             "comps": comps, "net_nodes": net_nodes, "pcb_only": pcb_only}
    return findings, facts
