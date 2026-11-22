"""Remote MCP server (Streamable HTTP at /mcp): read-only design tools for the user's own Claude.
Bearer-token auth + per-IP failure rate limit in BearerAuth; every call is written to audit_log."""
import contextvars
import functools
import inspect
import json
import os
from typing import Annotated

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field
from starlette.responses import JSONResponse

from app import auth, services
from app.core.db import init_db, session
from app.core.evidence import Envelope
from app.core.models import AuditLog

INSTRUCTIONS = """You are connected to the PCB Review Assistant for a 3D-printer mainboard (rev A, KiCad 10).
The tools are deterministic: they read the design files, ERC/DRC runs and indexed documents. They never guess.
Rules for your answers:
- Put an evidence label next to each claim, in the same sentence or bullet:
  TOOL-VERIFIED (quote the run_id), DATASHEET-CITED (file, page, and exact-part or series match), DESIGN-NOTE
  (the designer's own documents: schematic reference, notes, scripts; context only, never proof), or AI reasoning.
- A check is PASS only when every statement of its text is covered and passes: say "covered N of M" and name the open ones.
- Start any recommendation, prioritisation or judgement of your own with "AI reasoning:". Tools don't recommend.
- Never call a check PASS unless a tool result says PASS with evidence. NEEDS-REVIEW means no tool verdict yet.
- A DESIGN-NOTE never makes anything verified; say "the design notes say".
- Follow each result's explain_to_user field: it says what you may and may not claim.
- For ERC/DRC, lead with the number that needs attention, not the raw total; known-benign items are classified.
- If the design data can't answer, say so. Don't guess part values, pin numbers or net names.
- Give the user the view_url so they can see the parts highlighted in the review app.
- The review app (not this chat) is the record of truth for verdicts and findings.
- record_finding only stores the user's own decision (accept, reject, comment) when they ask you to: never on your own.
- Simulations: write the scenario spec from the user's words, show it (circuit, stimuli, limits and where each limit comes
  from), and call run_scenario only after they agree. Say which models are Vendor or Behavioral and whether validated."""

current_user = contextvars.ContextVar("current_user", default="local")
mcp = MCPServer(name="pcb-review", title="PCB Review Assistant", instructions=INSTRUCTIONS, version="phase2")


def audited(fn):
    """Run a service in a DB session (off the event loop) and log the call with the caller's user."""
    @functools.wraps(fn)
    async def wrapper(**kw):
        user = current_user.get()
        args = json.loads(json.dumps(kw, default=str))
        kw = {("from_" if k == "from" else k): v for k, v in kw.items()}  # 'from' is a keyword in Python

        def run():
            try:
                with session() as s:
                    env = fn(s, user=user, **kw)
                    s.add(AuditLog(user=user, tool=fn.__name__, args=args, verdict=env.verdict))
                    return env
            except services.NotFound as e:
                with session() as s:  # separate session: the failed one was rolled back
                    s.add(AuditLog(user=user, tool=fn.__name__, args=args, verdict="ERROR", result_ref=str(e)[:64]))
                raise ToolError(str(e)) from None
        return await anyio.to_thread.run_sync(run)
    sig = inspect.signature(fn)
    wrapper.__signature__ = sig.replace(parameters=list(sig.parameters.values())[2:])  # hide s, user from the schema
    del wrapper.__wrapped__
    return wrapper


RO = {"readOnlyHint": True, "openWorldHint": False}


@mcp.tool(annotations=RO)
@audited
def design_overview(s, user) -> Envelope:
    """Board summary: size, layers, counts, the functional blocks, check status totals, open findings, latest ERC/DRC.
    Start here."""
    return services.design_overview(s)


@mcp.tool(annotations=RO)
@audited
def get_block(s, user, key: Annotated[str, Field(description="block key, e.g. power, mcu, drv, safety, cm5, usb")]) -> Envelope:
    """One functional block: parts grouped by value, power rails, interfaces (shared nets) to other blocks,
    its manual checks and findings."""
    return services.get_block(s, key)


@mcp.tool(annotations=RO)
@audited
def get_component(s, user, refdes: Annotated[str, Field(description="reference designator, e.g. U10")]) -> Envelope:
    """One part: value, MPN, footprint, role in the design, every pin with its net, datasheet status
    (exact/series/missing/image-only), sourcing status, related checks and findings."""
    return services.get_component(s, refdes)


@mcp.tool(annotations=RO)
@audited
def get_net(s, user, name: Annotated[str, Field(description="net name exactly as in the schematic, e.g. +3V3, CM5_3V3")],
            page: int = 1) -> Envelope:
    """One net: class, whether it is a power rail, every pin on it (paged), current rule, findings."""
    return services.get_net(s, name, page=page)


@mcp.tool(annotations=RO)
@audited
def trace_path(s, user, from_: Annotated[str, Field(alias="from", description="refdes or net name")],
               to: Annotated[str, Field(description="refdes or net name")], via_rails: bool = False) -> Envelope:
    """Shortest connection between two parts or nets through the netlist (part, pins, net, part, ...).
    GND and power rails are skipped unless via_rails is true."""
    return services.trace_path(s, from_, to, via_rails=via_rails)


@mcp.tool(annotations=RO)
@audited
def search_docs(s, user, query: str,
                refdes: Annotated[str | None, Field(description="optional: favour this part's datasheet")] = None,
                k: int = 5) -> Envelope:
    """Search datasheets, the CM5 datasheet, the validation manual, the schematic reference and notes.
    Returns short excerpts with file, page and datasheet match type. Use part numbers in the query when you know them."""
    return services.search_docs(s, query, refdes=refdes, k=k)


@mcp.tool(annotations=RO)
@audited
def list_checks(s, user, block: str | None = None, status: str | None = None, type: str | None = None,
                text: str | None = None, page: int = 1) -> Envelope:
    """The 111 manual checks (IDs like PWR-01), filterable by block, status (NEEDS-REVIEW, BLOCKED, PASS, FAIL),
    type (e.g. 'Re-calculate') or text. Paged."""
    return services.list_checks(s, block=block, status=status, type=type, text=text, page=page)


@mcp.tool(annotations=RO)
@audited
def get_check(s, user, check_id: Annotated[str, Field(description="manual check ID, e.g. CM5-09")]) -> Envelope:
    """One manual check: full text, method, status, linked findings with their evidence, and passages pre-gathered
    for the reviewer. The result is recorded in the review app's findings feed."""
    return services.get_check(s, check_id, user=user, via="mcp", record=True)


@mcp.tool(annotations=RO)
@audited
def list_findings(s, user, status: Annotated[str | None, Field(description="OPEN, ACCEPTED, REJECTED or FIXED")] = None,
                  source: Annotated[str | None, Field(description="preloaded, ingest or rule")] = None,
                  verdict: str | None = None, check_id: str | None = None, text: str | None = None, page: int = 1) -> Envelope:
    """Findings (known issues, ingest notes, rule FAILs), filterable and paged, each with its strongest evidence line."""
    return services.list_findings(s, status=status, source=source, verdict=verdict, check_id=check_id, text=text, page=page)


@mcp.tool(annotations=RO)
@audited
def get_run(s, user, run: Annotated[str, Field(description="a run id, or erc / drc / verify / check for the latest of that kind")]) -> Envelope:
    """One ERC, DRC, verification or check run: status and result (ERC/DRC needs-attention breakdown, rule counts)."""
    return services.get_run(s, run)


@mcp.tool(annotations=RO)
@audited
def get_report(s, user, report_id: Annotated[str, Field(description="report id, or 'latest'")] = "latest") -> Envelope:
    """A generated report: title, result counts, the runs it used and a link to the PDF in the review app."""
    return services.get_report(s, report_id)


RUN = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}


@mcp.tool(annotations=RUN)
@audited
def run_check(s, user, check_id: Annotated[str, Field(description="manual check ID, e.g. PWR-05")]) -> Envelope:
    """Run one check's rules now on the ingested KiCad sources and record the result (automated checks: worst rule
    result with evidence; human-review checks: the pre-gathered evidence, status unchanged)."""
    return services.run_check(s, check_id, user=user, via="mcp")


@mcp.tool(annotations=RUN)
@audited
def run_erc(s, user) -> Envelope:
    """Start an ERC run (both rule variants, about a minute); a verification run follows it. Returns at once."""
    return services.run_tool(s, "erc", user=user)


@mcp.tool(annotations=RUN)
@audited
def run_drc(s, user) -> Envelope:
    """Start a DRC run with schematic parity (both rule variants, about a minute). Returns at once."""
    return services.run_tool(s, "drc", user=user)


@mcp.tool(annotations=RUN)
@audited
def create_report(s, user, kind: Annotated[str, Field(description="board, check, block or verify")] = "board",
                  scope: Annotated[str | None, Field(description="check id (PWR-05), block key (power) or verify run id")] = None) -> Envelope:
    """Generate a PDF report (the whole-board one lists every PASS with its evidence for spot-checking)."""
    return services.create_report(s, kind, scope, user=user)


@mcp.tool(annotations=RUN)
@audited
def record_finding(s, user, target: Annotated[str, Field(description="finding:KO-03, check_result:12, tool_run:<id>, or a finding id")],
                   verdict: Annotated[str, Field(description="accept, reject or comment")],
                   note: str | None = None) -> Envelope:
    """Store the user's own review decision, attributed to them and append-only. It never changes a tool verdict
    or a finding's status. Only when the user asks for it."""
    return services.record_finding(s, target, verdict, note=note, user=user)


@mcp.tool(annotations=RO)
@audited
def list_models(s, user) -> Envelope:
    """SPICE models: vendor or behavioral, which part each stands for, and whether it reproduced its cited datasheet figure."""
    from app.sim import service as sim
    return sim.list_models(s)


@mcp.tool(annotations=RO)
@audited
def get_scenario(s, user, scenario_id: Annotated[int, Field(description="scenario id from create_scenario")]) -> Envelope:
    """A simulation scenario spec: circuit, bindings, analysis, measurements, limits with their sources, state and hash."""
    from app.sim import service as sim
    return sim.get(s, scenario_id)


@mcp.tool(annotations=RO)
@audited
def get_sim_result(s, user, scenario_id: Annotated[int, Field(description="scenario id")]) -> Envelope:
    """The latest run of a scenario: measurements (worst case across variants), each limit's verdict with its source,
    the models used (vendor/behavioral, validated or not) and the estimates."""
    from app.sim import service as sim
    return sim.result(s, scenario_id)


@mcp.tool(annotations=RUN)
@audited
def create_scenario(s, user, spec: Annotated[dict, Field(description=(
        "Scenario spec: name; refs (parts from the design) or template; bindings {boundary net: 'V 24' | 'V PWL(...)' | "
        "'R 6' | 'I 2' | 'C 10u' | 'open'}; analysis ('op' | 'tran 1u 2m' | 'ac dec 100 10 1meg' | 'dc {src:NET} 0 5 0.01'); "
        "probes [{v: NET} | {i: NET} | {expr, name}]; measurements [{name, fn, probe, args}]; criteria [{measurement, min, max, "
        "source: {kind: cite, cite: {file, page, match, excerpt}} | {kind: target, target} | {kind: uncited, why}}]; "
        "variation {sweep_net, sweep_values, monte_carlo, seed}; check_ids; models {ref: model id}"))]) -> Envelope:
    """Save a simulation scenario as a draft (nothing runs). Turn the user's plain-English request into this spec,
    show it to them, and run it only after they agree."""
    from app.sim import service as sim
    return sim.create(s, spec, user)


@mcp.tool(annotations=RUN)
@audited
def run_scenario(s, user, scenario_id: Annotated[int, Field(description="scenario id")],
                 spec_hash: Annotated[str, Field(description="the spec_hash of the version the user agreed to")]) -> Envelope:
    """Confirm and queue a scenario the user has seen (the hash must match the current spec). Returns at once."""
    from app.sim import service as sim
    return sim.run(s, scenario_id, spec_hash, user)


# ---------------------------------------------------------------- HTTP wrapper

class BearerAuth:
    """ASGI middleware: Authorization: Bearer <token>. A valid token always passes (Claude's connector traffic comes
    from shared egress IPs, so other people's failures must not lock a valid user out). Bad/missing tokens are
    counted per client IP; after AUTH_MAX_FAILURES within AUTH_WINDOW_MIN they get 429 until the window clears."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        authz = headers.get("authorization", "")
        token = authz[7:].strip() if authz[:7].lower() == "bearer " else None
        ip = auth.client_ip(headers, (scope.get("client") or ["?"])[0])

        def check():
            with session() as s:
                user = auth.user_for_token(s, token)
                if user:
                    return user, None
                if auth.is_blocked(s, ip, "mcp"):
                    auth.record_failure(s, ip, "mcp", "blocked attempt", blocked=True)
                    return None, (429, "too many failed attempts; try again later",
                                  {"retry-after": str(60 * auth.retry_after_minutes(s, ip, "mcp"))})
                auth.record_failure(s, ip, "mcp", "missing token" if not token else "invalid token")
                return None, (401, "missing or invalid bearer token", {"www-authenticate": "Bearer"})

        user, err = await anyio.to_thread.run_sync(check)
        if err:
            code, msg, extra = err
            return await JSONResponse({"error": msg}, status_code=code, headers=extra)(scope, receive, send)
        tok = current_user.set(user)
        try:
            await self.app(scope, receive, send)
        finally:
            current_user.reset(tok)


def build_app():
    hosts = ["127.0.0.1:*", "localhost:*", "mcp:*"] + [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    base = os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
    inner = mcp.streamable_http_app(transport_security=TransportSecuritySettings(
        allowed_hosts=hosts, allowed_origins=["http://127.0.0.1:*", "http://localhost:*", base]))
    init_db()
    inner.add_middleware(BearerAuth)
    return inner


app = build_app()
