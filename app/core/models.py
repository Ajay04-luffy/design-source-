"""Tables per docs-generated/data-schemas.md (Phase 1 subset). Design rows carry version_id."""
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

EMBED_DIM = 384  # BAAI/bge-small-en-v1.5


def now():
    return datetime.now(timezone.utc)


class DesignVersion(Base):
    __tablename__ = "design_version"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # hash of source md5s
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    git_hash: Mapped[str | None] = mapped_column(String(40))
    source_md5: Mapped[dict] = mapped_column(JSON)
    counts: Mapped[dict] = mapped_column(JSON)
    board: Mapped[dict] = mapped_column(JSON)  # outline, layers, thickness, has_stackup
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Sheet(Base):
    __tablename__ = "sheet"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_version.id"), index=True)
    number: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(200))
    file: Mapped[str] = mapped_column(String(100))
    block_key: Mapped[str | None] = mapped_column(String(32))


class Component(Base):
    __tablename__ = "component"
    __table_args__ = (UniqueConstraint("version_id", "ref"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_version.id"), index=True)
    ref: Mapped[str] = mapped_column(String(16), index=True)
    value: Mapped[str] = mapped_column(String(200))
    footprint: Mapped[str] = mapped_column(String(200))
    sheet: Mapped[str] = mapped_column(String(32))
    block_key: Mapped[str | None] = mapped_column(String(32))
    mpn: Mapped[str | None] = mapped_column(String(100))
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    lcsc: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str | None] = mapped_column(Text)
    role: Mapped[dict | None] = mapped_column(JSON)  # schematic-reference role/why
    sourcing: Mapped[dict | None] = mapped_column(JSON)
    on_pcb: Mapped[bool] = mapped_column(Boolean, default=True)
    pcb: Mapped[dict | None] = mapped_column(JSON)  # x, y, rotation, side


class Pin(Base):
    __tablename__ = "pin"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_version.id"), index=True)
    ref: Mapped[str] = mapped_column(String(16), index=True)
    pin: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(64))
    type: Mapped[str] = mapped_column(String(32))
    net: Mapped[str] = mapped_column(String(128), index=True)
    x: Mapped[float | None] = mapped_column(Float)  # pad centre on the board, mm (board file coordinates)
    y: Mapped[float | None] = mapped_column(Float)


class Net(Base):
    __tablename__ = "net"
    __table_args__ = (UniqueConstraint("version_id", "name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_version.id"), index=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    cls: Mapped[str | None] = mapped_column(String(32))
    is_rail: Mapped[bool] = mapped_column(Boolean, default=False)
    pin_count: Mapped[int] = mapped_column(Integer)
    extra: Mapped[dict | None] = mapped_column(JSON)  # current_rule, differential_pair, mcu


class Block(Base):
    __tablename__ = "block"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_version.id"), index=True)
    key: Mapped[str] = mapped_column(String(32))
    no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    generic_type: Mapped[str] = mapped_column(String(32))
    purpose: Mapped[str | None] = mapped_column(Text)
    sheets: Mapped[list] = mapped_column(JSON)
    refs: Mapped[list] = mapped_column(JSON)
    rails: Mapped[list] = mapped_column(JSON)
    interfaces: Mapped[dict] = mapped_column(JSON)  # other block -> [nets]
    check_ids: Mapped[list] = mapped_column(JSON)


class Check(Base):
    __tablename__ = "check"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # manual ID, e.g. CM5-08
    chapter: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    block_key: Mapped[str | None] = mapped_column(String(32))
    method: Mapped[str] = mapped_column(String(32))  # auto | calc | datasheet | HUMAN-REVIEW
    status: Mapped[str] = mapped_column(String(16), default="NEEDS-REVIEW")


class Finding(Base):
    __tablename__ = "finding"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # KO-03, ING-PATH-1, ...
    version_id: Mapped[str | None] = mapped_column(ForeignKey("design_version.id"))
    source: Mapped[str] = mapped_column(String(16))  # preloaded | ingest | rule | mcp
    check_id: Mapped[str | None] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(8))
    verdict: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    refs: Mapped[list] = mapped_column(JSON, default=list)
    nets: Mapped[list] = mapped_column(JSON, default=list)
    scope: Mapped[str] = mapped_column(String(8), default="parts")  # parts | board (shown once at board level)
    locations: Mapped[list] = mapped_column(JSON, default=list)  # board points [{x, y, net, label}] (mm, board coordinates)
    note: Mapped[str | None] = mapped_column(Text)
    rule_id: Mapped[str | None] = mapped_column(String(40))  # rule findings: the rule that raised it
    change: Mapped[str | None] = mapped_column(String(64))  # set by design refresh: "new in version X" | "fixed in version X"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ReviewAction(Base):
    """Accept / reject / comment on a feed item. target = 'finding:KO-03' | 'check_result:12' | 'tool_run:<id>'."""
    __tablename__ = "review"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    target: Mapped[str] = mapped_column(String(80), index=True)
    user: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16))  # accept | reject | comment
    comment: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CheckResult(Base):
    """A verdict-bearing result shown in the findings feed (get_check / Run check)."""
    __tablename__ = "check_result"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    check_id: Mapped[str] = mapped_column(ForeignKey("check.id"), index=True)
    verdict: Mapped[str] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON)
    user: Mapped[str] = mapped_column(String(64))
    via: Mapped[str] = mapped_column(String(8))  # mcp | web
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ToolRun(Base):
    __tablename__ = "tool_run"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # run id, e.g. erc-20261122-0001
    kind: Mapped[str] = mapped_column(String(16))  # erc | drc | ingest
    version_id: Mapped[str | None] = mapped_column(String(16))
    tool_version: Mapped[str | None] = mapped_column(String(64))
    args: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued | running | done | error
    summary: Mapped[dict | None] = mapped_column(JSON)
    raw_path: Mapped[str | None] = mapped_column(String(300))
    user: Mapped[str] = mapped_column(String(64), default="system")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Document(Base):
    __tablename__ = "document"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file: Mapped[str | None] = mapped_column(String(200), index=True)
    sha256: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))  # datasheet | manual | sheets_pdf | reference_json | cm5
    mpn: Mapped[str | None] = mapped_column(String(100))
    refs: Mapped[list] = mapped_column(JSON, default=list)
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    index_check: Mapped[str | None] = mapped_column(String(200))
    match: Mapped[str | None] = mapped_column(String(8))  # exact | series | None
    text_status: Mapped[str] = mapped_column(String(24))  # ok | no_searchable_text | missing
    pages: Mapped[int | None] = mapped_column(Integer)
    licensed_private: Mapped[bool] = mapped_column(Boolean, default=True)


class Chunk(Base):
    __tablename__ = "chunk"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("document.id"), index=True)
    page: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    refs: Mapped[list] = mapped_column(JSONB, default=list)
    mpns: Mapped[list] = mapped_column(JSONB, default=list)
    embedding = mapped_column(Vector(EMBED_DIM))


class GraphNode(Base):
    __tablename__ = "graph_node"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_version.id"), index=True)
    key: Mapped[str] = mapped_column(String(160))  # "comp:U10", "pin:U10.3", "net:V3IN", "block:power"
    kind: Mapped[str] = mapped_column(String(16))
    attrs: Mapped[dict] = mapped_column(JSON, default=dict)


class GraphEdge(Base):
    __tablename__ = "graph_edge"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_version.id"), index=True)
    src: Mapped[str] = mapped_column(String(160))
    dst: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(16))  # has | on | in | iface


class McpToken(Base):
    __tablename__ = "mcp_token"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user: Mapped[str] = mapped_column(String(64), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user: Mapped[str] = mapped_column(String(64), index=True)
    tool: Mapped[str] = mapped_column(String(64))
    args: Mapped[dict] = mapped_column(JSON)
    verdict: Mapped[str | None] = mapped_column(String(16))
    result_ref: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class WebUser(Base):
    __tablename__ = "web_user"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(16), default="reviewer")  # owner | reviewer | layout (auth.ROLES)


class AuthFailure(Base):
    __tablename__ = "auth_failure"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ip: Mapped[str] = mapped_column(String(64), index=True)
    surface: Mapped[str] = mapped_column(String(8))  # web | mcp
    detail: Mapped[str | None] = mapped_column(String(200))
    blocked: Mapped[bool] = mapped_column(Boolean, default=False)  # this attempt was refused by the block
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class Scenario(Base):
    """A simulation scenario spec (app.sim.scenario.Scenario): draft until confirmed; an edit makes a new draft."""
    __tablename__ = "scenario"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    spec: Mapped[dict] = mapped_column(JSON)
    spec_hash: Mapped[str] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(12), default="draft")  # draft | confirmed
    created_by: Mapped[str] = mapped_column(String(64))
    confirmed_by: Mapped[str | None] = mapped_column(String(64))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Job(Base):
    """Postgres-backed queue (worker uses SELECT ... FOR UPDATE SKIP LOCKED)."""
    __tablename__ = "job"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))  # ingest | erc | drc | verify | sim
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Report(Base):
    """A generated report (HTML + PDF under DATA_DIR/reports/<id>/)."""
    __tablename__ = "report"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # verify | board | check | block
    scope: Mapped[str | None] = mapped_column(String(48), index=True)  # check id, block key, verify run id
    version_id: Mapped[str | None] = mapped_column(String(16))
    git_hash: Mapped[str | None] = mapped_column(String(40))
    run_ids: Mapped[dict] = mapped_column(JSON, default=dict)  # verify / erc / drc run ids used
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class RuleResult(Base):
    """One rule outcome in a verification run (app.rules.engine.Result, persisted)."""
    __tablename__ = "rule_result"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("tool_run.id"), index=True)
    rule_id: Mapped[str] = mapped_column(String(48), index=True)
    check_ids: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text)
    refs: Mapped[list] = mapped_column(JSON, default=list)
    nets: Mapped[list] = mapped_column(JSON, default=list)
    locations: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    estimates: Mapped[list] = mapped_column(JSON, default=list)
    margin: Mapped[float | None] = mapped_column(Float)
    fix: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(300), index=True)
