"""The read-only design queries behind the MCP tools and the web API. Each returns an Envelope (app.core.evidence)."""
import re

from sqlalchemy import func, select

from app.core import graph as kg
from app.core.evidence import Envelope, Evidence, cap, doc_note, ev_line, explain, fit, short_title, view_url
from app.core.models import (Block, Check, CheckResult, Component, DesignVersion, Document, Finding, Net, Pin,
                             ToolRun)
from app.core.rag import search

_graphs = {}
OVERVIEW_MAX_BYTES = 12000


class NotFound(LookupError):
    pass


def active_version(s):
    v = s.scalar(select(DesignVersion).where(DesignVersion.active))
    if v is None:
        raise NotFound("no design has been ingested yet")
    return v


def latest_run(s, kind):
    return s.scalar(select(ToolRun).where(ToolRun.kind == kind, ToolRun.status == "done")
                    .order_by(ToolRun.finished_at.desc()).limit(1))


def tool_ev(s, kind, excerpt):
    r = latest_run(s, kind)
    return Evidence(label="TOOL-VERIFIED", tool=kind, run_id=r.id, excerpt=cap(excerpt)) if r else None


def finding_evidence(s, f):
    """Seeded evidence -> Evidence. Tool items pinned to a run_id keep it if that run exists and finished;
    unpinned ones get the latest finished run of that tool. Otherwise the item is dropped, never shown as verified."""
    out = []
    for e in f.evidence or []:
        if e["label"] == "TOOL-VERIFIED":
            if e.get("run_id"):
                r = s.get(ToolRun, e["run_id"])
                ev = (Evidence(label="TOOL-VERIFIED", tool=e["tool"], run_id=r.id, excerpt=cap(e.get("excerpt")))
                      if r and r.status == "done" else None)
            else:
                ev = tool_ev(s, e["tool"], e.get("excerpt", ""))
            if ev:
                out.append(ev)
        else:
            out.append(Evidence(label="DATASHEET-CITED", file=e["file"], page=e.get("page"), section=e.get("section"),
                                match=e.get("match"), excerpt=cap(e.get("excerpt"))))
    return out


def finding_view_url(f):
    # short link: the viewer resolves the finding's own parts, nets or board locations (/api/locate?finding=)
    return view_url(finding=f.id)


def finding_row(s, f):
    return {"id": f.id, "view_url": finding_view_url(f), "locations": f.locations or [], "verdict": f.verdict, "severity": f.severity, "status": f.status, "check_id": f.check_id,
            "title": f.title, "short_title": short_title(f.title), "note": f.note, "evidence": [e.model_dump(exclude_none=True) for e in finding_evidence(s, f)]}


def graph(s, vid):
    if vid not in _graphs:
        pins = [dict(ref=r, pin=p, net=n) for r, p, n in s.execute(select(Pin.ref, Pin.pin, Pin.net).where(Pin.version_id == vid))]
        blocks = [dict(key=b.key, interfaces=b.interfaces) for b in s.scalars(select(Block).where(Block.version_id == vid))]
        _graphs.clear()
        _graphs[vid] = kg.load(s, vid, pins, blocks)
    return _graphs[vid]


def docs_for(s, ref):
    return [d for d in s.scalars(select(Document).where(Document.kind.in_(["datasheet", "cm5"]))) if ref in (d.refs or [])]


def part_key(value):
    m = re.match(r"[A-Z0-9]+", value or "")
    return m.group() if m and len(m.group()) >= 6 else None


def checks_mentioning(s, ref, value):
    key = part_key(value)
    out = []
    for c in s.scalars(select(Check)):
        hit = re.search(rf"\b{re.escape(ref)}\b", c.text)
        if not hit and key:
            hit = next((key[:n] for n in range(len(key), 5, -1) if key[:n] in c.text), None)
        if hit:
            out.append({"id": c.id, "type": c.type, "status": c.status, "text": cap(c.text, 160)})
    return out


def findings_touching(s, refs=(), nets=(), include_board=True):
    fs = s.scalars(select(Finding).where(Finding.status != "SUPERSEDED")).all()
    if not include_board:
        fs = [f for f in fs if f.scope != "board"]
    return [f for f in fs if set(refs) & set(f.refs or []) or set(nets) & set(f.nets or [])]


# ---------------------------------------------------------------- tools

def run_view(r):
    """Compact ERC/DRC result: needs-attention first, by type with benign counts, both rule variants."""
    if r is None:
        return None
    if "all_checks" not in (r.summary or {}):  # run from before the classification existed
        return {"run_id": r.id, "note": "old-format run; start a new ERC/DRC run for the breakdown"}

    def variant(v):
        return {g: {"total": x["total"], "needs_attention": x["needs_attention"], "benign": x["benign"],
                    "by_type": [{"type": t, "count": (f"≥{d['count']}" if d["capped"] else d["count"]),
                                 "attention": d["attention"], "benign": d["benign"],
                                 **({"why": d["reason"]} if d["attention"] else {})}  # benign reasons: in the run/feed
                                for t, d in sorted(x["by_type"].items(), key=lambda kv: -kv[1]["attention"])]}
                for g, x in v.items() if isinstance(x, dict) and "by_type" in x}
    sm = r.summary
    return {"run_id": r.id, "finished_at": r.finished_at, "verdict": run_verdict(sm),
            "needs_attention": sm["needs_attention"], "total": sm["total"],
            "project_settings": {"needs_attention": sm["project"]["needs_attention"], "total": sm["project"]["total"],
                                 **{g: {"total": x["total"], "needs_attention": x["needs_attention"]}
                                    for g, x in sm["project"].items() if isinstance(x, dict) and "by_type" in x}},
            "all_checks_on": variant(sm["all_checks"])}


def run_verdict(summary):
    """FAIL only when an item needing attention is an error (e.g. unconnected items); warnings alone need review."""
    if summary and "by_status" in summary:  # verify run: worst rule result
        bs = summary["by_status"]
        return "FAIL" if bs["FAIL"] else "NEEDS-REVIEW" if bs["NEEDS-REVIEW"] or bs["BLOCKED"] else "PASS"
    if not summary or "all_checks" not in summary:
        return "INFO"
    att = [d for g in summary["all_checks"].values() if isinstance(g, dict) and "by_type" in g
           for d in g["by_type"].values() if d["attention"]]
    if any(d["severity"] == "error" for d in att):
        return "FAIL"
    return "NEEDS-REVIEW" if att else "PASS"


def run_line(kind, r):
    if r is None:
        return f"{kind.upper()}: not run yet"
    if kind == "verify":
        sm, cs = r.summary, list((r.summary or {}).get("checks", {}).values())
        return (f"VERIFY: {sm['results']} rule results ({', '.join(f'{n} {k}' for k, n in sm['by_status'].items() if n)}); "
                f"{sm['findings']} failing subject(s), {sm['fixed']} fixed; automated checks: "
                + ", ".join(f"{cs.count(k)} {k}" for k in ("PASS", "NEEDS-REVIEW", "BLOCKED", "FAIL") if cs.count(k)))
    if "all_checks" not in (r.summary or {}):
        return f"{kind.upper()}: old-format run {r.id}"
    sm = r.summary
    return (f"{kind.upper()}: {sm['needs_attention']} need attention of {sm['total']} reported with all checks on "
            f"(project settings: {sm['project']['needs_attention']} of {sm['project']['total']})")


def design_overview(s):
    v = active_version(s)
    b = v.board
    blocks = s.scalars(select(Block).where(Block.version_id == v.id).order_by(Block.no)).all()
    status = dict(s.execute(select(Check.status, func.count()).group_by(Check.status)).all())
    open_f = s.scalars(select(Finding).where(Finding.status == "OPEN")).all()
    findings = sorted((f for f in open_f if f.severity != "info"), key=lambda f: f.id)
    notes = sorted((f for f in open_f if f.severity == "info"), key=lambda f: f.id)
    erc, drc, ver = latest_run(s, "erc"), latest_run(s, "drc"), latest_run(s, "verify")
    ev = [e for e in (tool_ev(s, "ingest", f"parsed {v.counts['parts']} parts, {v.counts['connected_nets']} connected nets, "
                                           f"{v.counts['footprints']} footprints"),
                      erc and tool_ev(s, "erc", run_line("erc", erc)),
                      drc and tool_ev(s, "drc", run_line("drc", drc)),
                      ver and tool_ev(s, "verify", run_line("verify", ver))) if e]

    def row(f, note=False):
        fe = finding_evidence(s, f)
        line = ev_line(fe[0]) if fe else "none (no tool run or citation yet)"
        if note:  # ingest notes are all INFO: id, title and source are enough
            return {"id": f.id, "short_title": short_title(f.title), "evidence": line}
        r = {"id": f.id, "verdict": f.verdict, "severity": f.severity, "short_title": short_title(f.title),
             "evidence": line, "view_url": finding_view_url(f)}
        if f.check_id:
            r["check_id"] = f.check_id
        if f.scope != "parts":
            r["scope"] = f.scope
        return r
    data = {
        "board": {"title": b["title"], "status": b["status"], "size_mm": b["outline_mm"], "copper_layers": len(b["layers"]),
                  "thickness_mm": b["thickness_mm"], "has_stackup": b["has_stackup"], "open_links": len(b["open_links"])},
        "counts": v.counts, "design_version": v.id,
        "blocks": [{"key": x.key, "title": x.title, "parts": len(x.refs), "checks": len(x.check_ids)} for x in blocks],
        "checks_by_status": status,
        "open_findings": [row(f) for f in findings],
        "notes": [row(f, note=True) for f in notes],
        "erc": run_view(erc), "drc": run_view(drc),
        "verify": ver and {"run_id": ver.id, "by_status": ver.summary["by_status"], "failing_subjects": ver.summary["findings"]},
    }
    extra = ["ERC/DRC: lead with needs_attention; 'benign' items are classified per the Phase 0 review "
             "(e.g. single-use labels on connected nets, routing stubs, no-connect parity, cosmetic silkscreen)."]
    if not b["has_stackup"]:
        extra.append("The board has no stackup data: impedance results are BLOCKED; don't estimate them.")
    summary = (f"{b['title']}: {v.counts['parts']} parts, {len(blocks)} blocks, {len(findings)} open findings + "
               f"{len(notes)} notes, {status.get('NEEDS-REVIEW', 0)} checks to review. "
               + "; ".join(run_line(k, r) for k, r in (("erc", erc), ("drc", drc), ("verify", ver))))
    # the "start here" call carries the ERC/DRC breakdown and every open finding: a larger, still chat-sized budget
    return fit(Envelope(verdict="INFO", summary=summary, data=data, evidence=ev,
                        explain_to_user=explain(ev, extra=extra), view_url=view_url()), max_bytes=OVERVIEW_MAX_BYTES)


def get_block(s, key):
    v = active_version(s)
    b = s.scalar(select(Block).where(Block.version_id == v.id, Block.key == key))
    if b is None:
        keys = s.scalars(select(Block.key).where(Block.version_id == v.id)).all()
        raise NotFound(f"no block {key!r}; blocks are: {', '.join(keys)}")
    comps = s.scalars(select(Component).where(Component.version_id == v.id, Component.block_key == key)).all()
    by_value = {}
    for c in sorted(comps, key=lambda c: (re.sub(r"\d", "", c.ref), int(re.sub(r"\D", "", c.ref) or 0))):
        by_value.setdefault(c.value, []).append(c.ref)
    checks = s.scalars(select(Check).where(Check.id.in_(b.check_ids)).order_by(Check.id)).all()
    fs = findings_touching(s, refs=b.refs)
    ev = [tool_ev(s, "ingest", f"block {key}: {len(b.refs)} parts from sheets {', '.join(b.sheets)}")]
    data = {"key": b.key, "title": b.title, "type": b.generic_type, "purpose": b.purpose, "sheets": b.sheets,
            "parts_by_value": [{"value": val, "refs": refs} for val, refs in by_value.items()],
            "rails": b.rails, "interfaces": [{"block": o, "nets": ns} for o, ns in b.interfaces.items()],
            # ids only: the full text of any check is one get_check call away, and the list must not be trimmed
            "checks": [{"id": c.id, "type": c.type, "status": c.status} for c in checks],
            "findings": [{"id": f.id, "verdict": f.verdict, "short_title": short_title(f.title)} for f in fs]}
    return fit(Envelope(verdict="INFO", summary=f"Block {key} ({b.title}): {len(b.refs)} parts, {len(b.rails)} rails, "
                                                 f"{len(checks)} checks, {len(fs)} findings",
                        data=data, evidence=[e for e in ev if e], explain_to_user=explain([e for e in ev if e]),
                        view_url=view_url(refs=b.refs[:40])))


def get_component(s, refdes):
    v = active_version(s)
    ref = refdes.strip().upper()
    c = s.scalar(select(Component).where(Component.version_id == v.id, Component.ref == ref))
    if c is None:
        raise NotFound(f"no part {refdes!r} in design version {v.id}")
    pins = sorted(s.scalars(select(Pin).where(Pin.version_id == v.id, Pin.ref == ref)).all(),
                  key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.pin)])  # 1, 2, …, 10, A1
    docs = docs_for(s, ref)
    notes = [n for n in (doc_note(d.text_status, d.mpn, d.refs) for d in docs) if n]
    if not docs and c.on_pcb and c.sheet and not ref.startswith(("R", "C", "TP", "H")):
        notes.append(f"No datasheet document is indexed for {ref}: say so rather than quoting values.")
    if ref[0] in "RC" and not docs:
        notes.append("Passives have no datasheet PDF here; only an LCSC link exists (docs/datasheet-links.csv).")
    fs = findings_touching(s, refs=[ref])
    nets = sorted({p.net for p in pins if not p.net.startswith("unconnected-")})
    ev = [tool_ev(s, "ingest", f"{ref} = {c.value}, footprint {c.footprint}; pins: " +
                  ", ".join(f"{p.pin} {p.name or ''}->{p.net}" for p in pins[:12]))]
    ev = [e for e in ev if e]
    data = {"ref": ref, "value": c.value, "mpn": c.mpn, "manufacturer": c.manufacturer, "lcsc": c.lcsc,
            "footprint": c.footprint, "sheet": c.sheet, "block": c.block_key, "description": c.description,
            "role": c.role and {k: c.role.get(k) for k in ("block", "where", "why")},
            "sourcing": c.sourcing and {k: c.sourcing.get(k) for k in ("status", "lifecycle", "package_verified", "pinout_verified")},
            "pcb": c.pcb and {k: c.pcb.get(k) for k in ("x", "y", "rotation_deg", "side")},
            "pins": [{"pin": p.pin, "name": p.name, "type": p.type, "net": p.net} for p in pins],
            "datasheets": [{"file": d.file, "match": d.match, "index_check": d.index_check, "text_status": d.text_status}
                           for d in docs],
            "checks": checks_mentioning(s, ref, c.value),
            "findings": [finding_row(s, f) for f in fs]}
    return fit(Envelope(verdict="INFO", summary=f"{ref}: {c.value}" + (f" ({c.role.get('block')})" if c.role else "")
                        + f", {len(pins)} pins, {len(fs)} findings",
                        data=data, evidence=ev, explain_to_user=explain(ev, doc_notes=notes),
                        view_url=view_url(refs=[ref], nets=nets[:10])))


def get_net(s, name, page=1, page_size=60):
    v = active_version(s)
    n = s.scalar(select(Net).where(Net.version_id == v.id, Net.name == name))
    if n is None:
        close = s.scalars(select(Net.name).where(Net.version_id == v.id, Net.name.ilike(f"%{name}%")).limit(10)).all()
        raise NotFound(f"no net {name!r}" + (f"; similar: {', '.join(close)}" if close else ""))
    rows = s.execute(select(Pin, Component.value).join(Component, (Component.ref == Pin.ref) & (Component.version_id == Pin.version_id))
                     .where(Pin.version_id == v.id, Pin.net == name).order_by(Pin.ref, Pin.pin)).all()
    total = len(rows)
    rows = rows[(page - 1) * page_size: page * page_size]
    fs = findings_touching(s, nets=[name])
    ev = [e for e in [tool_ev(s, "ingest", f"net {name}: {total} pins")] + [e for f in fs for e in finding_evidence(s, f)] if e]
    data = {"name": name, "class": n.cls, "is_rail": n.is_rail, "pin_count": total, "page": page,
            "pages": -(-total // page_size), "current_rule": (n.extra or {}).get("current_rule"),
            "differential_pair": (n.extra or {}).get("differential_pair"), "mcu": (n.extra or {}).get("mcu"),
            "pins": [{"ref": p.ref, "pin": p.pin, "name": p.name, "part": val} for p, val in rows],
            "findings": [finding_row(s, f) for f in fs]}
    return fit(Envelope(verdict="INFO", summary=f"Net {name} ({n.cls}{', rail' if n.is_rail else ''}): {total} pins, {len(fs)} findings",
                        data=data, evidence=ev, explain_to_user=explain(ev),
                        view_url=view_url(refs=sorted({p.ref for p, _ in rows})[:20], nets=[name])))


def trace_path(s, from_, to, via_rails=False):
    v = active_version(s)
    g = graph(s, v.id)
    try:
        path = kg.trace(g, from_.strip(), to.strip(), via_rails=via_rails)
    except KeyError as e:
        raise NotFound(f"{e.args[0]!r} is not a part or net in the design")
    except Exception:
        hint = "" if via_rails else " Power rails and GND were excluded; retry with via_rails=true to allow them."
        return Envelope(verdict="INFO", summary=f"No path between {from_} and {to}.{hint}", data={"path": []},
                        evidence=[e for e in [tool_ev(s, "ingest", "graph search found no path")] if e],
                        explain_to_user=explain([]), view_url=view_url(refs=[from_, to]))
    hops = []
    for a, b in zip(path, path[1:]):
        comp, net = (a, b) if a.startswith("comp:") else (b, a)
        hops.append({"part": comp[5:], "pins": sorted(g.edges[a, b].get("pins", [])), "net": net[4:]})
    refs = [p[5:] for p in path if p.startswith("comp:")]
    nets = [p[4:] for p in path if p.startswith("net:")]
    ev = [e for e in [tool_ev(s, "ingest", " -> ".join(p.split(":", 1)[1] for p in path))] if e]
    return Envelope(verdict="INFO", summary=f"{from_} to {to}: {len(refs)} parts, {len(nets)} nets"
                    + ("" if via_rails else " (rails and GND excluded)"),
                    data={"path": [p.split(":", 1)[1] for p in path], "hops": hops}, evidence=ev,
                    explain_to_user=explain(ev, extra=["The path is connectivity only; it says nothing about signal direction or function."]),
                    view_url=view_url(refs=refs, nets=nets))


def search_docs(s, query, refdes=None, k=5):
    v = active_version(s)
    known = frozenset(s.scalars(select(Component.ref).where(Component.version_id == v.id)))
    k = max(1, min(k, 10))
    res = search(s, query, refdes=refdes, k=k, known_refs=known)
    named = {refdes.upper()} if refdes else set()
    named |= {r for r in re.findall(r"\b[A-Z]{1,3}\d{1,3}\b", query) if r in known}
    notes, statuses = [], []
    for r in sorted(named):
        for d in docs_for(s, r):
            statuses.append({"ref": r, "file": d.file, "mpn": d.mpn, "text_status": d.text_status, "match": d.match})
            n = doc_note(d.text_status, d.mpn, d.refs)
            if n:
                notes.append(n)
        if not docs_for(s, r):
            notes.append(f"No datasheet document is indexed for {r}.")
    qt = [t for t in re.findall(r"[a-z0-9.]+", query.lower()) if len(t) > 2]
    ev, hits = [], []
    for c, d, score in res:
        low = c.text.lower()
        at = min((low.find(t) for t in qt if t in low), default=0)
        excerpt = cap(c.text[max(0, at - 80):])
        section = None if c.page else (d.kind if d.kind != "reference_json" else "schematic-reference.json")
        ev.append(Evidence(label="DATASHEET-CITED", file=d.file, page=c.page, section=section, match=d.match, excerpt=excerpt))
        hits.append({"file": d.file, "page": c.page, "kind": d.kind, "match": d.match, "refs": d.refs[:6] if d.kind == "datasheet" else c.refs[:6],
                     "score": score, "excerpt": excerpt})
    summary = f"{len(hits)} passages for {query!r}" + (f" (refdes {refdes})" if refdes else "")
    if not hits and notes:
        summary = "No searchable passages; see the notes on the named parts' datasheets."
    return fit(Envelope(verdict="INFO", summary=summary, data={"hits": hits, "datasheet_status": statuses}, evidence=ev,
                        explain_to_user=explain(ev, doc_notes=notes, extra=[
                            "Excerpts are short quotes; cite file and page. Search finds passages, it doesn't verify a design value."]),
                        view_url=view_url(refs=sorted(named))))


def list_checks(s, block=None, status=None, type=None, text=None, page=1, page_size=25):
    q = select(Check).order_by(Check.id)
    if block:
        q = q.where(Check.block_key == block)
    if status:
        q = q.where(Check.status == status.upper())
    if type:
        q = q.where(Check.type.ilike(f"%{type}%"))
    if text:
        q = q.where(Check.text.ilike(f"%{text}%"))
    rows = s.scalars(q).all()
    total = len(rows)
    rows = rows[(page - 1) * page_size: page * page_size]
    ev = [e for e in [tool_ev(s, "ingest", f"{total} of 111 manual checks match")] if e]
    return Envelope(verdict="INFO", summary=f"{total} checks match; page {page} of {max(1, -(-total // page_size))}",
                    data={"total": total, "page": page, "checks": [
                        {"id": c.id, "block": c.block_key, "type": c.type, "method": c.method, "status": c.status,
                         "text": cap(c.text, 160)} for c in rows]},
                    evidence=ev, explain_to_user=explain(ev, extra=[
                        "Status comes from the app's database: NEEDS-REVIEW means no tool result yet, not a problem found."]),
                    view_url=view_url())


def get_check(s, check_id, user="local", via="mcp", record=True):
    c = s.get(Check, check_id.strip().upper())
    if c is None:
        raise NotFound(f"no check {check_id!r}; IDs look like PWR-01, CM5-09")
    fs = s.scalars(select(Finding).where(Finding.check_id == c.id)).all()
    pre = search_docs(s, c.text[:300], k=3)  # evidence pre-gathered for the reviewer
    ev = [e for f in fs for e in finding_evidence(s, f)] + pre.evidence
    refs = sorted({r for f in fs for r in (f.refs or [])})
    extra = [f"This check is '{c.type}' (method {c.method}): a person decides it; tools only gather evidence."
             if c.method == "HUMAN-REVIEW" else
             f"This check is '{c.type}': no automated rule exists yet (Phase 2), so it stays {c.status}."]
    if c.status == "BLOCKED":
        extra.append("BLOCKED: required input data is missing (e.g. the fab stackup); don't estimate around it.")
    extra.append("The passages under 'related_passages' were found by search for context; they are not a verdict.")
    data = {"id": c.id, "chapter": c.chapter, "type": c.type, "method": c.method, "block": c.block_key, "status": c.status,
            "text": c.text, "findings": [finding_row(s, f) for f in fs], "related_passages": pre.data["hits"]}
    env = fit(Envelope(verdict=c.status, summary=f"{c.id} ({c.type}): {c.status}" + (f"; {len(fs)} linked findings" if fs else ""),
                       data=data, evidence=ev, explain_to_user=explain(ev, extra=extra),
                       view_url=view_url(refs=refs, check=c.id)))
    if record:
        s.add(CheckResult(check_id=c.id, verdict=env.verdict, summary=env.summary,
                          evidence=[e.model_dump(exclude_none=True) for e in env.evidence], user=user, via=via))
        s.flush()
    return env
