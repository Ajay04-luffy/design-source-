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
    with session() as s:  # DRC/ERC evidence without the 60 s kicad run (covered in test_kicad_runs)
        now = datetime.now(timezone.utc)
        for kind, summ in (("erc", {"violations": {"total": 336}}),
                           ("drc", {"violations": {"total": 822}, "unconnected": {"total": 16}, "parity": {"total": 341}})):
            s.merge(ToolRun(id=f"{kind}-test", kind=kind, version_id=ingested[0], args=[], status="done",
                            summary=summ, finished_at=now))
    return ingested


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
             ("search_docs", {"query": "TPS62933 input voltage"}), ("list_checks", {}), ("get_check", {"check_id": "CM5-09"})]


@pytest.mark.parametrize("name,args", ALL_CALLS)
def test_every_tool_envelope_size_and_no_unbacked_pass(tools_db, name, args):
    env = call(name, args)
    assert len(env.model_dump_json()) <= RESULT_MAX_BYTES + 500  # summary note may add a little after trimming
    assert env.verdict != "PASS" or env.evidence
    assert env.view_url.startswith("http") and "/view" in env.view_url
    assert "Label every claim" in env.explain_to_user
    for e in env.evidence:
        assert e.run_id if e.label == "TOOL-VERIFIED" else (e.file and (e.page or e.section))


def test_tools_listed_without_internal_params(tools_db):
    from mcp.client.client import Client
    from app.mcp_server import mcp

    async def go():
        async with Client(mcp) as c:
            return await c.list_tools()
    tools = {t.name: t for t in asyncio.run(go()).tools}
    assert set(tools) == {n for n, _ in ALL_CALLS}
    for t in tools.values():
        assert not {"s", "user"} & set(t.input_schema.get("properties", {}))
        assert t.annotations.read_only_hint


def test_design_overview(tools_db):
    env = call("design_overview")
    d = env.data
    assert d["counts"]["parts"] == 1179 and d["counts"]["connected_nets"] == 802 and len(d["blocks"]) == 12
    assert d["board"]["has_stackup"] is False and "impedance" in env.explain_to_user
    assert {e.tool for e in env.evidence} == {"ingest", "erc", "drc"}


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
    assert {"pin": "3", "name": "VIN", "type": d["pins"][2]["type"], "net": "V3IN"} in d["pins"]
    assert d["datasheets"][0]["match"] == "exact" and d["datasheets"][0]["text_status"] == "ok"


def test_get_component_image_only_datasheet(tools_db):
    env = call("get_component", {"refdes": "Y1"})
    assert env.data["datasheets"][0]["text_status"] == "no_searchable_text"
    assert "image-only" in env.explain_to_user and any(f["id"] == "KO-08" for f in env.data["findings"])


def test_get_component_missing_datasheet(tools_db):
    env = call("get_component", {"refdes": "U32"})
    assert env.data["datasheets"][0]["text_status"] == "missing"
    assert "No datasheet is loaded for MAX31856MUD+T" in env.explain_to_user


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
