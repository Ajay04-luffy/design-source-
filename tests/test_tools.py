"""Every MCP tool: through the in-process MCP client (schema, envelope, audit) and the services directly."""
import asyncio
import json
import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, func, select

from app import services
from app.core.evidence import RESULT_MAX_BYTES, Envelope
from app.core.models import AuditLog, CheckResult, ToolRun

DOCS = {"docs/datasheets/U10_TPS62933DRLR_C3200405.pdf", "hw/ref/cm5-datasheet.pdf",
        "docs/datasheets/Y1_X322525MMB4SI_C70582.pdf", "MAX31856MUD+T"}


@pytest.fixture(scope="module")
def tools_db(ingested):
    from app.core.db import DATA_DIR, session
    from app.ingest.docs import ingest_docs
    ingest_docs(os.path.join(DATA_DIR, "design", ingested[0]), only=DOCS)
    with session() as s:  # DRC/ERC evidence without the 2 min kicad runs (covered in test_kicad_runs)
        add_fake_run(s, "erc", "erc-test", ingested[0], datetime.now(timezone.utc))
        add_fake_run(s, "drc", "drc-test", ingested[0], datetime.now(timezone.utc))
    return ingested


def item(t, desc, severity="warning", top=None):
    return {"type": t, "severity": severity, "description": top or t, "items": [{"description": desc}]}


def add_fake_run(s, kind, rid, vid, finished):
    from app.kicad_runs import summarize
    if kind == "erc":
        rep = lambda vs: {"sheets": [{"violations": vs}]}
        project = rep([item("lib_symbol_mismatch", "Symbol U6 [LM393]")])
        allc = rep([item("lib_symbol_mismatch", "Symbol U6 [LM393]"), item("single_global_label", "Global Label 'V3IN'")])
    else:
        rep = lambda vs, unc: {"violations": vs, "unconnected_items": unc, "schematic_parity": []}
        unc = [item("unconnected_items", "Pad 2 [+5V] of D78 on F.Cu", "error")]
        project = rep([item("track_dangling", "Track [GND] on F.Cu")], unc)
        allc = rep([item("track_dangling", "Track [GND] on F.Cu"), item("lib_footprint_mismatch", "Footprint BZ1")], unc)
    ctx = {"pins": {"V3IN": 5}, "cls": {}}
    sp, sa = summarize(kind, project, ctx), summarize(kind, allc, ctx)
    s.merge(ToolRun(id=rid, kind=kind, version_id=vid, args=[], status="done", finished_at=finished,
                    summary={"project": sp, "all_checks": sa, "needs_attention": sa["needs_attention"], "total": sa["total"]}))


def call(name, args=None):
    from mcp.client.client import Client
    from app.mcp_server import mcp

    async def go():
        async with Client(mcp) as c:
            return await c.call_tool(name, args or {})
    r = asyncio.run(go())
    if r.is_error:
        raise LookupError(r.content[0].text)
    return Envelope.model_validate(r.structured_content)


def audit_count(db, tool):
    return db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.tool == tool))


ALL_CALLS = [("design_overview", {}), ("get_block", {"key": "drv"}), ("get_component", {"refdes": "U10"}),
             ("get_net", {"name": "GND"}), ("trace_path", {"from": "U11", "to": "U12"}),
             ("search_docs", {"query": "TPS62933 input voltage"}), ("list_checks", {}), ("get_check", {"check_id": "CM5-09"}),
             ("list_findings", {}), ("get_run", {"run": "erc"}), ("run_check", {"check_id": "MCU-07"})]
WRITE_TOOLS = {"run_check", "run_erc", "run_drc", "create_report", "record_finding", "create_scenario", "run_scenario"}
OTHER_TOOLS = {"run_erc", "run_drc", "create_report", "record_finding", "get_report",
               "list_models", "get_scenario", "get_sim_result", "create_scenario", "run_scenario"}  # tested on their own below


@pytest.mark.parametrize("name,args", ALL_CALLS)
def test_every_tool_envelope_size_and_no_unbacked_pass(tools_db, name, args):
    env = call(name, args)
    budget = services.OVERVIEW_MAX_BYTES if name == "design_overview" else RESULT_MAX_BYTES
    assert len(env.model_dump_json()) <= budget + 500  # summary note may add a little after trimming
    assert env.verdict != "PASS" or env.evidence
    assert env.view_url.startswith("http") and (env.view_url.endswith("/") or "/view?" in env.view_url)
    assert "evidence label next to each claim" in env.explain_to_user and "AI reasoning:" in env.explain_to_user
    for e in env.evidence:
        assert e.run_id if e.label == "TOOL-VERIFIED" else (e.file and (e.page or e.section))


def test_tools_listed_without_internal_params(tools_db):
    from mcp.client.client import Client
    from app.mcp_server import mcp

    async def go():
        async with Client(mcp) as c:
            return await c.list_tools()
    tools = {t.name: t for t in asyncio.run(go()).tools}
    assert set(tools) == {n for n, _ in ALL_CALLS} | OTHER_TOOLS
    for t in tools.values():
        assert not {"s", "user"} & set(t.input_schema.get("properties", {}))
        assert t.annotations.read_only_hint == (t.name not in WRITE_TOOLS), t.name


def test_design_overview(tools_db):
    env = call("design_overview")
    d = env.data
    assert d["counts"]["parts"] == 1179 and d["counts"]["connected_nets"] == 802 and len(d["blocks"]) == 12
    assert d["board"]["has_stackup"] is False and "impedance" in env.explain_to_user
    assert {e.tool for e in env.evidence} == {"ingest", "erc", "drc"}
    assert "truncated" not in d  # the start-here call keeps every finding and block


def test_overview_view_url_is_main_screen(tools_db):  # 1
    url = call("design_overview").view_url
    assert url.endswith("/") and "/view?" not in url
    from app.core.evidence import view_url
    assert view_url().endswith("/") and view_url(refs=["U10"]).endswith("/view?refs=U10")


def test_overview_erc_drc_breakdown(tools_db):  # 2
    d = call("design_overview").data
    drc, erc = d["drc"], d["erc"]
    assert drc["needs_attention"] == 2 and drc["total"] == 3  # BZ1 footprint + 1 open link; the stub is benign
    assert drc["project_settings"] == {"needs_attention": 1, "total": 2, "violations": {"total": 1, "needs_attention": 0},
                                       "unconnected": {"total": 1, "needs_attention": 1}, "parity": {"total": 0, "needs_attention": 0}}
    rows = drc["all_checks_on"]["violations"]["by_type"]
    assert rows[0]["type"] == "lib_footprint_mismatch" and rows[0]["attention"] == 1  # attention first
    assert next(r for r in rows if r["type"] == "track_dangling")["benign"] == 1
    assert erc["needs_attention"] == 1 and erc["all_checks_on"]["violations"]["benign"] == 1
    assert "DRC: 2 need attention of 3" in call("design_overview").summary


def test_overview_findings_evidence_and_split(tools_db):  # 3
    env = call("design_overview")
    d = env.data
    assert len(d["open_findings"]) == 20 and len(d["notes"]) == 4  # KO-01..KO-20
    assert "20 open findings + 4 notes" in env.summary
    ev = {f["id"]: f["evidence"] for f in d["open_findings"]}
    assert ev["KO-03"] == "DATASHEET-CITED hw/ref/cm5-datasheet.pdf p. 20 (exact match)"
    assert ev["KO-01"] == "TOOL-VERIFIED drc drc-test"
    assert ev["KO-12"].startswith("none")  # README-only finding: no tool run or citation
    assert all(n["evidence"].startswith("TOOL-VERIFIED ingest ") for n in d["notes"])
    assert next(f for f in d["open_findings"] if f["id"] == "KO-01")["scope"] == "board"
    assert d["drc"]["verdict"] == "FAIL" and d["erc"]["verdict"] == "NEEDS-REVIEW"  # open link = error; ERC warnings only


def test_short_titles_cut_at_word_boundary(tools_db, db):  # 4
    from app.core.evidence import short_title
    from app.core.models import Finding
    for f in call("design_overview").data["open_findings"]:
        full = db.get(Finding, f["id"]).title
        st = f["short_title"]
        assert len(st) <= 100
        if st != full:
            stem = st[:-1]
            assert st.endswith("…") and full.startswith(stem) and not full[len(stem)].isalnum(), (st, full)
    assert short_title("word " * 30).endswith("word…") and len(short_title("x" * 300)) == 100


def test_instructions_require_labels_and_ai_reasoning_prefix(tools_db):  # 5
    from app.mcp_server import INSTRUCTIONS
    env = call("get_component", {"refdes": "U10"})
    for text in (INSTRUCTIONS, env.explain_to_user):
        assert "evidence label next to each claim" in text and "AI reasoning:" in text


def test_ko16_pinned_run_locations_and_link(tools_db, db):
    from datetime import timedelta
    from app.core.db import session
    from app.core.models import Finding
    f = db.get(Finding, "KO-16")
    assert f.scope == "board" and f.severity == "medium" and f.verdict == "NEEDS-REVIEW"
    assert len(f.locations) == 16 and {p["net"] for p in f.locations} >= {"VMOT_P", "VMOT_GATE", "M1_OA1", "M10_OA1"}
    assert "16 vias" in f.title and "VMOT_P (1 via)" in f.title
    assert services.finding_evidence(db, f) == []  # pinned run absent in this database: never shown as verified
    with session() as s:
        add_fake_run(s, "drc", "drc-20261121-230808-4c0b", tools_db[0], datetime.now(timezone.utc) - timedelta(days=1))
    db.expire_all()
    ev = services.finding_evidence(db, db.get(Finding, "KO-16"))
    assert [e.run_id for e in ev] == ["drc-20261121-230808-4c0b"]  # pinned, although drc-test is newer
    row = next(r for r in call("design_overview").data["open_findings"] if r["id"] == "KO-16")
    assert row["view_url"].endswith("/view?finding=KO-16") and row["scope"] == "board"
    net = call("get_net", {"name": "VMOT_P"}).data
    assert next(x for x in net["findings"] if x["id"] == "KO-16")["locations"]
    with session() as s:
        s.execute(delete(ToolRun).where(ToolRun.id == "drc-20261121-230808-4c0b"))


def test_overview_uses_latest_run(tools_db):  # 6
    from datetime import timedelta
    from app.core.db import session
    with session() as s:
        add_fake_run(s, "drc", "drc-older", tools_db[0], datetime.now(timezone.utc) - timedelta(days=1))
        add_fake_run(s, "drc", "drc-newer", tools_db[0], datetime.now(timezone.utc) + timedelta(seconds=5))
    assert call("design_overview").data["drc"]["run_id"] == "drc-newer"
    with session() as s:
        s.execute(delete(ToolRun).where(ToolRun.id.in_(["drc-older", "drc-newer"])))


def test_get_block(tools_db):
    d = call("get_block", {"key": "power"}).data
    assert {"V3IN", "+3V3"} <= set(d["rails"]) and len(d["checks"]) == 30
    assert any(p["value"] == "TPS54560DDAR" and p["refs"] == ["U7", "U8", "U9"] for p in d["parts_by_value"])
    with pytest.raises(LookupError, match="blocks are"):
        call("get_block", {"key": "nope"})


def test_get_component_exact_datasheet(tools_db):
    env = call("get_component", {"refdes": "u10"})
    d = env.data
    assert d["ref"] == "U10" and d["block"] == "power"
    assert {"pin": "3", "name": "VIN", "type": "power_in", "net": "V3IN"} in d["pins"]
    assert [p["pin"] for p in d["pins"]] == [str(i) for i in range(1, 9)]  # natural pin order
    assert d["datasheets"][0]["match"] == "exact" and d["datasheets"][0]["text_status"] == "ok"


def test_get_component_image_only_datasheet(tools_db):
    env = call("get_component", {"refdes": "Y1"})
    assert env.data["datasheets"][0]["text_status"] == "no_searchable_text"
    assert "image-only" in env.explain_to_user and any(f["id"] == "KO-08" for f in env.data["findings"])


def test_get_component_owner_supplied_datasheet(tools_db):  # U32 was "missing" until the owner supplied it (23 Nov)
    env = call("get_component", {"refdes": "U32"})
    ds = env.data["datasheets"][0]
    assert ds["text_status"] == "ok" and ds["match"] == "exact" and ds["file"].endswith("U32_MAX31856MUD-T_C2653162.pdf")


def test_get_net_cm5_3v3_cites_cm5_p20(tools_db):
    env = call("get_net", {"name": "CM5_3V3"})
    assert {"J57", "F16", "F17"} <= {p["ref"] for p in env.data["pins"]}
    ko3 = next(f for f in env.data["findings"] if f["id"] == "KO-03")
    assert any(e.get("file") == "hw/ref/cm5-datasheet.pdf" and e.get("page") == 20 for e in ko3["evidence"])
    assert any(e.label == "DATASHEET-CITED" and e.page == 20 for e in env.evidence)


def test_get_net_paging(tools_db):
    p1, p2 = call("get_net", {"name": "GND"}).data, call("get_net", {"name": "GND", "page": 2}).data
    assert p1["pages"] >= 2 and not {(p["ref"], p["pin"]) for p in p1["pins"]} & {(p["ref"], p["pin"]) for p in p2["pins"]}


def test_trace_path(tools_db):
    env = call("trace_path", {"from": "U10", "to": "J54", "via_rails": True})
    assert "D18" in env.data["path"] and "VBUS_C" in env.data["path"]
    assert call("trace_path", {"from": "U10", "to": "J54"}).data["path"] == []  # rails excluded: no signal path
    with pytest.raises(LookupError):
        call("trace_path", {"from": "U10", "to": "NOPE_NET"})


def test_search_docs_cites_and_flags_image_only(tools_db):
    env = call("search_docs", {"query": "CM5 3.3 V output maximum current"})
    assert env.data["hits"][0]["file"] == "hw/ref/cm5-datasheet.pdf"
    env = call("search_docs", {"query": "crystal load capacitance", "refdes": "Y1"})
    assert env.data["datasheet_status"][0]["text_status"] == "no_searchable_text"
    assert "image-only" in env.explain_to_user
    assert all(len(h["excerpt"]) <= 300 for h in env.data["hits"])


def test_list_and_get_check(tools_db):
    d = call("list_checks", {"block": "cm5"}).data
    assert d["total"] == 12 and {c["id"] for c in d["checks"]} >= {"CM5-08", "CM5-09"}
    assert call("list_checks", {"status": "blocked"}).data["checks"][0]["id"] == "CM5-12"
    assert call("list_checks", {"page": 5}).data["checks"][0]["id"]  # 111 checks, 25 per page
    env = call("get_check", {"check_id": "cm5-09"})
    assert env.verdict == "NEEDS-REVIEW" and env.data["findings"][0]["id"] == "KO-03"


def test_feed_vs_audit(tools_db, db):
    before_audit, before_feed = audit_count(db, "get_net"), db.scalar(select(func.count()).select_from(CheckResult))
    call("get_net", {"name": "+3V3"})
    assert audit_count(db, "get_net") == before_audit + 1
    assert db.scalar(select(func.count()).select_from(CheckResult)) == before_feed  # lookups don't feed
    call("get_check", {"check_id": "PWR-01"})
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(CheckResult)) == before_feed + 1
    assert db.scalar(select(AuditLog.verdict).where(AuditLog.tool == "get_check").order_by(AuditLog.id.desc()).limit(1)) == "NEEDS-REVIEW"


def test_failed_lookup_is_audited(tools_db, db):
    n = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.verdict == "ERROR"))
    with pytest.raises(LookupError, match="no part"):
        call("get_component", {"refdes": "U999"})
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.verdict == "ERROR")) == n + 1


def test_tool_evidence_dropped_without_run(tools_db, db):
    with db.begin_nested():
        db.execute(delete(ToolRun).where(ToolRun.kind == "drc"))
        f = services.finding_evidence(db, db.get(services.Finding, "KO-01"))
        assert f == []  # no finished DRC run: the claim is not shown as verified
        db.rollback()


# ---------------------------------------------------------------- Phase 2 tools

def test_run_check_automated_and_human(tools_db, db):
    env = call("run_check", {"check_id": "mcu-07"})
    assert env.verdict == "PASS" and env.evidence and env.data["results"][0]["rule"] == "boot0_level"
    assert env.data["coverage"]["covered"] == env.data["coverage"]["total"] == 1 and "covered 1 of 1" in env.summary
    run = db.get(ToolRun, env.data["run_id"])
    assert run.kind == "check" and run.status == "done" and run.args == ["MCU-07"]
    assert db.scalar(select(CheckResult).where(CheckResult.check_id == "MCU-07").order_by(CheckResult.at.desc()).limit(1)).verdict == "PASS"
    pwr05 = call("run_check", {"check_id": "PWR-05"})  # VPROG condition not met; the dissipation statement is uncovered
    assert pwr05.verdict == "NEEDS-REVIEW" and pwr05.data["coverage"]["uncovered"] == ["Sense-resistor loss at 15 A = 0.56 W within its rating"]
    assert call("run_check", {"check_id": "CM5-09"}).verdict == "NEEDS-REVIEW"  # human check: evidence only
    with pytest.raises(LookupError):
        call("run_check", {"check_id": "NOPE-1"})


def test_run_erc_queues_once_and_get_run(tools_db, db):
    from app.core.models import Job
    db.execute(delete(Job).where(Job.kind == "erc", Job.status.in_(["queued", "running"])))  # no worker runs in tests
    db.commit()
    first, again = call("run_erc"), call("run_erc")
    assert first.verdict == "INFO" and first.data["queued"] and not again.data["queued"]
    db.execute(delete(Job).where(Job.id == first.data["job"]))
    db.commit()
    env = call("get_run", {"run": "erc"})
    assert env.data["run_id"] == "erc-test" and env.evidence[0].run_id == "erc-test"
    assert call("get_run", {"run": "erc-test"}).data["run_id"] == "erc-test"
    with pytest.raises(LookupError):
        call("get_run", {"run": "erc-nope-1"})


def test_create_and_get_report(tools_db):
    env = call("create_report", {"kind": "check", "scope": "PWR-05"})
    assert env.data["kind"] == "check" and env.data["pdf_url"].endswith(f"/api/reports/{env.data['id']}/pdf")
    assert call("get_report", {"report_id": "latest"}).data["id"] == env.data["id"]
    with pytest.raises(LookupError):
        call("create_report", {"kind": "check", "scope": "NOPE-1"})


def test_record_finding_append_only_and_attributed(tools_db, db):
    from app.core.models import Finding, ReviewAction
    from app.mcp_server import current_user
    tok = current_user.set("test-prof")
    try:
        before = db.get(Finding, "KO-05").status
        env = call("record_finding", {"target": "KO-05", "verdict": "accept", "note": "agree"})
        assert env.data["target"] == "finding:KO-05" and env.data["user"] == "test-prof"
        call("record_finding", {"target": "finding:KO-05", "verdict": "comment", "note": "second look"})
        db.expire_all()
        assert db.get(Finding, "KO-05").status == before  # never changes the status or the verdict
        rows = db.scalars(select(ReviewAction).where(ReviewAction.target == "finding:KO-05", ReviewAction.user == "test-prof")).all()
        assert [r.action for r in rows][-2:] == ["accept", "comment"]
        for bad in ({"target": "KO-05", "verdict": "approve"}, {"target": "KO-05", "verdict": "comment"},
                    {"target": "finding:NOPE", "verdict": "accept"}):
            with pytest.raises(LookupError):
                call("record_finding", bad)
    finally:
        current_user.reset(tok)


def test_list_findings_filters_and_pages(tools_db):
    d = call("list_findings", {"source": "preloaded"}).data
    assert d["total"] == 20 and all(f["source"] == "preloaded" for f in d["findings"])
    assert call("list_findings", {"check_id": "CM5-09"}).data["findings"][0]["id"] == "KO-03"
    p2 = call("list_findings", {"source": "preloaded", "page": 2}).data  # 20 per page: 18 fit on page 1
    assert p2["total"] == 20 and p2["page"] == 2 and p2["findings"] == []
    ko17 = call("list_findings", {"check_id": "PWR-05"}).data["findings"]
    assert [f["id"] for f in ko17] == ["KO-17"] and ko17[0]["verdict"] == "NEEDS-REVIEW"



def test_simulation_tools_draft_confirm_and_hash(tools_db, db):
    from app.core.models import Job
    spec = {"name": "U7 feedback divider at 12 V", "refs": ["R49", "R50"], "bindings": {"+12V": "V 12", "B12_FB": "open"},
            "analysis": "op", "measurements": [{"name": "vfb", "fn": "final", "probe": {"v": "B12_FB"}}]}
    env = call("create_scenario", {"spec": spec})
    sid, h = env.data["id"], env.data["spec_hash"]
    assert env.data["state"] == "draft" and env.view_url.endswith(f"/sim/{sid}")
    assert call("get_scenario", {"scenario_id": sid}).data["spec_hash"] == h
    with pytest.raises(LookupError, match="changed"):
        call("run_scenario", {"scenario_id": sid, "spec_hash": "0000000000000000"})
    q = call("run_scenario", {"scenario_id": sid, "spec_hash": h})
    assert q.data["job"] and "queued" in q.summary
    db.execute(delete(Job).where(Job.id == q.data["job"]))
    db.commit()
    assert call("get_sim_result", {"scenario_id": sid}).summary.endswith("not run yet")
    with pytest.raises(LookupError, match="invalid scenario spec"):
        call("create_scenario", {"spec": {"name": "x"}})
    models_env = call("list_models")
    assert {m["id"] for m in models_env.data["models"]} >= {"TPS2493_BEH", "BSC070N10NS5"}
