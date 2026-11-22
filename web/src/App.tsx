import { Fragment, useCallback, useEffect, useState } from "react";
import { api, Envelope, FeedItem, openReport, post, ReportRow, Unauthorized } from "./api";
import { EvidenceLine, VerdictBadge } from "./Badges";
import Feed from "./Feed";
import Sim from "./Sim";
import Targets from "./Targets";
import Sims from "./Sims";
import Viewer, { Highlight } from "./Viewer";

type Block = { key: string; no: number; title: string; parts: number; checks: number; pill: string; open_findings: number; layout: { id: string; title: string; status: string }[] };
type CheckRow = { id: string; block: string; type: string; method: string; status: string; text: string };
type SearchRes = {
  parts: { ref: string; value: string; block: string }[];
  nets: { name: string; pins: number; rail: boolean }[];
  checks: { id: string; status: string; text: string }[];
};

const btn = "rounded border border-zinc-300 px-2 py-1 text-sm hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800";

function readUrl(): { refs: string[]; nets: string[]; check: string | null; finding: string | null } {
  const q = new URLSearchParams(location.search);
  const list = (k: string) => (q.get(k) || "").split(",").filter(Boolean);
  return { refs: list("refs"), nets: list("nets"), check: q.get("check"), finding: q.get("finding") };
}

export default function App() {
  const [me, setMe] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    api("/api/me").then((r) => setMe(r.user)).catch(() => setMe(null));
  }, []);
  if (me === undefined) return null;
  if (me === null) return <Login onDone={setMe} />;
  if (location.pathname === "/help/connector") return <Help />;
  if (location.pathname.startsWith("/sim/")) return <Sim id={location.pathname.split("/")[2]} />;
  if (location.pathname === "/targets") return <Targets />;
  if (location.pathname === "/sims") return <Sims />;
  return <Main me={me} onLogout={() => setMe(null)} />;
}

function Login({ onDone }: { onDone: (u: string) => void }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <form
        className="w-full max-w-xs space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr("");
          try {
            onDone((await post("/api/login", { name, password })).user);
          } catch (x: any) {
            setErr(x.message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <h1 className="text-lg font-semibold">PCB review</h1>
        <div>
          <label htmlFor="name" className="block text-sm">Name</label>
          <input id="name" autoComplete="username" value={name} onChange={(e) => setName(e.target.value)}
            className="mt-1 w-full rounded border border-zinc-300 bg-transparent px-2 py-1.5 dark:border-zinc-700" />
        </div>
        <div>
          <label htmlFor="pw" className="block text-sm">Password</label>
          <input id="pw" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded border border-zinc-300 bg-transparent px-2 py-1.5 dark:border-zinc-700" />
        </div>
        {err && <p role="alert" className="text-sm text-red-600">{err}</p>}
        <button disabled={busy || !name || !password} className="w-full rounded bg-zinc-900 py-1.5 text-white disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-900">
          Log in
        </button>
      </form>
    </main>
  );
}

function Help() {
  const [text, setText] = useState("");
  useEffect(() => {
    fetch("/api/help/connector", { credentials: "same-origin" }).then((r) => r.text()).then(setText);
  }, []);
  return (
    <main className="mx-auto max-w-3xl p-4">
      <a href="/" className="text-sm text-sky-700 underline dark:text-sky-400">Back to the review</a>
      <pre className="mt-3 whitespace-pre-wrap font-sans text-sm leading-relaxed">{text}</pre>
    </main>
  );
}

function Main({ me, onLogout }: { me: string; onLogout: () => void }) {
  const init = readUrl();
  const [overview, setOverview] = useState<Envelope | null>(null);
  const [feed, setFeed] = useState<FeedItem[]>([]);
  const [lookups, setLookups] = useState(false);
  const [layout, setLayout] = useState(new URLSearchParams(location.search).get("layout") === "1");
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [hl, setHl] = useState<Highlight>({ refs: init.refs, nets: init.nets, finding: init.finding, seq: 0 });
  const [selected, setSelected] = useState<string | null>(init.finding ? `finding:${init.finding}` : null);
  const [check, setCheck] = useState<string | null>(init.check);
  const [reports, setReports] = useState(false);
  const [err, setErr] = useState("");

  const guard = useCallback((p: Promise<any>) => p.catch((e) => (e instanceof Unauthorized ? onLogout() : setErr(e.message))), [onLogout]);
  const loadFeed = useCallback(() => guard(api<FeedItem[]>(`/api/feed?lookups=${lookups}`).then(setFeed)), [lookups, guard]);
  const loadAll = useCallback(() => {
    guard(api<Envelope>("/api/overview").then(setOverview));
    guard(api<Block[]>("/api/blocks").then(setBlocks));
    loadFeed();
  }, [guard, loadFeed]);
  useEffect(loadAll, [loadAll]);
  useEffect(() => {
    const t = setInterval(loadFeed, 15000); // connector results arrive without a page action
    return () => clearInterval(t);
  }, [loadFeed]);

  const show = (refs: string[], nets: string[], target: string | null = null) => {
    const finding = target?.startsWith("finding:") ? target.slice(8) : null;
    setHl((h) => ({ refs, nets, finding, seq: h.seq + 1 }));
    setSelected(target);
    const q = new URLSearchParams();
    if (refs.length) q.set("refs", refs.join(","));
    if (nets.length) q.set("nets", nets.join(","));
    if (finding) q.set("finding", finding);
    history.replaceState(null, "", `/view?${q}`);
  };

  const status = overview?.data?.checks_by_status ?? {};
  const boardFails = (overview?.data?.open_findings ?? []).filter((f: any) => f.scope === "board" && f.verdict === "FAIL");
  return (
    <div className="flex h-screen flex-col">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-zinc-200 px-4 py-2 dark:border-zinc-800">
        <h1 className="font-semibold">Printer mainboard · rev A</h1>
        <div className="flex gap-1.5 text-sm" aria-label="Check totals">
          <span className="text-zinc-500">Checks:</span>
          <span>{status.PASS ?? 0} pass</span>/
          <span className="text-red-700 dark:text-red-400">{status.FAIL ?? 0} fail</span>/
          <span className="text-amber-700 dark:text-amber-400">{status["NEEDS-REVIEW"] ?? 0} to review</span>/
          <span className="text-violet-700 dark:text-violet-400">{status.BLOCKED ?? 0} blocked</span>
          <span className="text-zinc-500">(of 111)</span>
        </div>
        {boardFails.length > 0 && (
          <div className="flex gap-1.5 text-sm" aria-label="Board-level findings">
            <span className="text-zinc-500">Board-level:</span>
            {boardFails.map((f: any) => (
              <span key={f.id} className="rounded bg-red-100 px-1.5 text-red-800 dark:bg-red-900/50 dark:text-red-300" title={f.short_title}>
                {f.id} {f.short_title.split(" (")[0]}
              </span>
            ))}
          </div>
        )}
        <div className="ml-auto flex items-center gap-2 text-sm">
          <button className={btn} onClick={() => setReports(!reports)} aria-expanded={reports}>Reports</button>
          <a href="/sims" className="text-sky-700 underline dark:text-sky-400">Simulations</a>
          <a href="/targets" className="text-sky-700 underline dark:text-sky-400">Design targets</a>
          <a href="/help/connector" className="text-sky-700 underline dark:text-sky-400">Open in Claude</a>
          <span className="text-zinc-500">{me}</span>
          <button className={btn} onClick={() => post("/api/logout").finally(onLogout)}>Log out</button>
        </div>
      </header>
      {err && (
        <p role="alert" className="bg-red-50 px-4 py-1 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">
          {err} <button className="underline" onClick={() => setErr("")}>dismiss</button>
        </p>
      )}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <section className="flex min-h-0 flex-col border-zinc-200 lg:w-[55%] lg:border-r dark:border-zinc-800">
          <div className="space-y-2 border-b border-zinc-200 p-3 dark:border-zinc-800">
            <Search onPart={(r) => show([r], [])} onNet={(n) => show([], [n])} onCheck={setCheck} />
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <RunButtons reload={loadFeed} guard={guard} />
              <label className="ml-auto flex items-center gap-1.5" title="Board-side items only: open links, fast-pair routing, via joints, track current, DRC, footprints">
                <input type="checkbox" checked={layout} onChange={(e) => setLayout(e.target.checked)} />
                Layout
              </label>
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={lookups} onChange={(e) => setLookups(e.target.checked)} />
                Show lookups
              </label>
            </div>
          </div>
          {reports && <ReportsPanel onClose={() => setReports(false)} guard={guard} />}
          {check && <CheckPanel id={check} onClose={() => setCheck(null)} onShow={show} reload={loadFeed} guard={guard} />}
          <div className="min-h-0 flex-1 overflow-y-auto p-3">
            <Feed items={layout ? feed.filter((i) => i.layout) : feed} selected={selected} reload={loadFeed} onSelect={(i) => show(i.refs, i.nets, i.target)} />
          </div>
        </section>
        <section className="flex min-h-[60vh] flex-1 flex-col lg:min-h-0">
          <div className="min-h-0 flex-[3] border-b border-zinc-200 dark:border-zinc-800">
            <Viewer highlight={hl} />
          </div>
          <div className="min-h-0 flex-[2] overflow-y-auto">
            <Blocks blocks={blocks} onCheck={setCheck} guard={guard} layout={layout} onFinding={(id) => show([], [], `finding:${id}`)} />
          </div>
        </section>
      </div>
    </div>
  );
}

function Search({ onPart, onNet, onCheck }: { onPart: (r: string) => void; onNet: (n: string) => void; onCheck: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<SearchRes | null>(null);
  useEffect(() => {
    if (q.trim().length < 2) return setRes(null);
    const t = setTimeout(() => api<SearchRes>(`/api/search?q=${encodeURIComponent(q)}`).then(setRes).catch(() => setRes(null)), 200);
    return () => clearTimeout(t);
  }, [q]);
  const pick = (f: () => void) => () => {
    f();
    setQ("");
  };
  return (
    <div className="relative">
      <label htmlFor="search" className="sr-only">Search parts, nets and checks</label>
      <input
        id="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && setQ("")}
        placeholder="Search parts, nets and checks, e.g. U10, CM5_3V3, PWR-04"
        className="w-full rounded border border-zinc-300 bg-transparent px-2 py-1.5 text-sm dark:border-zinc-700"
      />
      {res && (
        <div className="absolute z-10 mt-1 max-h-96 w-full overflow-y-auto rounded border border-zinc-200 bg-white p-1 text-sm shadow-lg dark:border-zinc-700 dark:bg-zinc-900">
          {res.parts.map((p) => (
            <button key={p.ref} onClick={pick(() => onPart(p.ref))} className="block w-full rounded px-2 py-1 text-left hover:bg-zinc-100 dark:hover:bg-zinc-800">
              <span className="font-mono">{p.ref}</span> {p.value} <span className="text-zinc-500">· {p.block}</span>
            </button>
          ))}
          {res.nets.map((n) => (
            <button key={n.name} onClick={pick(() => onNet(n.name))} className="block w-full rounded px-2 py-1 text-left hover:bg-zinc-100 dark:hover:bg-zinc-800">
              <span className="font-mono">{n.name}</span> <span className="text-zinc-500">net · {n.pins} pins{n.rail ? " · rail" : ""}</span>
            </button>
          ))}
          {res.checks.map((c) => (
            <button key={c.id} onClick={pick(() => onCheck(c.id))} className="block w-full rounded px-2 py-1 text-left hover:bg-zinc-100 dark:hover:bg-zinc-800">
              <span className="font-mono">{c.id}</span> <span className="text-zinc-500">{c.text}</span>
            </button>
          ))}
          {!res.parts.length && !res.nets.length && !res.checks.length && <p className="px-2 py-1 text-zinc-500">No matches</p>}
        </div>
      )}
    </div>
  );
}

function RunButtons({ reload, guard }: { reload: () => void; guard: (p: Promise<any>) => Promise<any> }) {
  const [msg, setMsg] = useState("");
  const run = (kind: string) =>
    guard(post(`/api/runs/${kind}`).then((r) => {
      setMsg(r.queued ? `${kind.toUpperCase()} queued; the result appears in the feed` : r.detail);
      setTimeout(reload, 1000);
    }));
  return (
    <>
      <button className={btn} onClick={() => run("erc")}>Run ERC</button>
      <button className={btn} onClick={() => run("drc")}>Run DRC</button>
      <button className={btn} onClick={() => run("verify")}>Verify</button>
      {msg && <span className="text-xs text-zinc-500" aria-live="polite">{msg}</span>}
    </>
  );
}

function CheckPanel({ id, onClose, onShow, reload, guard }: {
  id: string;
  onClose: () => void;
  onShow: (refs: string[], nets: string[]) => void;
  reload: () => void;
  guard: (p: Promise<any>) => Promise<any>;
}) {
  const [env, setEnv] = useState<Envelope | null>(null);
  useEffect(() => {
    guard(api<Envelope>(`/api/checks/${id}`).then(setEnv));
  }, [id, guard]);
  if (!env) return null;
  const d = env.data;
  const refs: string[] = [...new Set<string>(d.findings.flatMap((f: any) => f.refs ?? []))];
  return (
    <div className="max-h-[45%] overflow-y-auto border-b border-zinc-200 bg-zinc-50 p-3 text-sm dark:border-zinc-800 dark:bg-zinc-900/50">
      <div className="flex items-start gap-2">
        <VerdictBadge v={env.verdict} />
        <span className="font-mono">{d.id}</span>
        <span className="text-zinc-500">{d.type} · {d.block}</span>
        <button onClick={onClose} className="ml-auto text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-100" aria-label="Close check">✕</button>
      </div>
      <p className="mt-1.5">{d.text}</p>
      <div className="mt-2 flex gap-2">
        <button className={btn} onClick={() => guard(post(`/api/checks/${id}/run`).then(() => reload()))}>
          Run check
        </button>
        {refs.length > 0 && <button className={btn} onClick={() => onShow(refs, [])}>Show in viewer</button>}
      </div>
      {env.evidence.length > 0 && (
        <ul className="mt-2 space-y-1">
          {env.evidence.map((e, n) => <EvidenceLine key={n} e={e} />)}
        </ul>
      )}
      {(env.data?.sims ?? []).length > 0 && (
        <p className="mt-2 text-xs">
          Simulations:{" "}
          {env.data.sims.map((x: any) => <a key={x.id} href={`/sim/${x.id}`} className="text-sky-700 underline dark:text-sky-400" style={{ marginRight: 8 }}>{x.name}{x.verdict ? ` (${x.verdict.toLowerCase()})` : ""}</a>)}
        </p>
      )}
      <p className="mt-2 text-xs text-zinc-500">{env.explain_to_user}</p>
    </div>
  );
}

function ReportsPanel({ onClose, guard }: { onClose: () => void; guard: (p: Promise<any>) => Promise<any> }) {
  const [rows, setRows] = useState<ReportRow[]>([]);
  const [kind, setKind] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => guard(api<ReportRow[]>(`/api/reports${kind ? `?kind=${kind}` : ""}`).then(setRows)), [kind, guard]);
  useEffect(() => {
    load();
  }, [load]);
  const board = () => {
    setBusy(true);
    guard(openReport("board").then(load)).finally(() => setBusy(false));
  };
  return (
    <div className="max-h-[45%] overflow-y-auto border-b border-zinc-200 bg-zinc-50 p-3 text-sm dark:border-zinc-800 dark:bg-zinc-900/50">
      <div className="flex items-center gap-2">
        <span className="font-medium">Reports</span>
        <label className="sr-only" htmlFor="rep-kind">Kind</label>
        <select id="rep-kind" value={kind} onChange={(e) => setKind(e.target.value)} className="rounded border border-zinc-300 bg-transparent px-1 py-0.5 text-xs dark:border-zinc-700">
          <option value="">all kinds</option>
          <option value="verify">verification runs</option>
          <option value="board">whole board</option>
          <option value="check">checks</option>
          <option value="block">blocks</option>
        </select>
        <button className={btn} onClick={board} disabled={busy}>{busy ? "Building…" : "New whole-board report"}</button>
        <button onClick={onClose} className="ml-auto text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-100" aria-label="Close reports">✕</button>
      </div>
      <table className="mt-2 w-full text-xs">
        <thead className="text-left text-zinc-500">
          <tr><th className="font-normal">Report</th><th className="font-normal">Results</th><th className="font-normal">By</th><th className="font-normal">When</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="py-0.5 pr-2"><a className="text-sky-700 underline dark:text-sky-400" href={`/api/reports/${r.id}/pdf`} target="_blank" rel="noreferrer">{r.title}</a></td>
              <td className="pr-2">{Object.entries(r.counts ?? {}).filter(([, n]) => n).map(([k, n]) => `${n} ${k}`).join(", ") || "-"}</td>
              <td className="pr-2">{r.created_by}</td>
              <td>{new Date(r.created_at).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" })}</td>
            </tr>
          ))}
          {!rows.length && <tr><td colSpan={4} className="py-1 text-zinc-500">No reports yet.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function Blocks({ blocks, onCheck, guard, layout, onFinding }: {
  blocks: Block[]; onCheck: (id: string) => void; guard: (p: Promise<any>) => Promise<any>; layout: boolean; onFinding: (id: string) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [rows, setRows] = useState<CheckRow[]>([]);
  useEffect(() => {
    if (open) guard(api<Envelope>(`/api/checks?block=${open}`).then((e) => setRows(e.data.checks)));
  }, [open, guard]);
  if (layout) {
    const withItems = blocks.filter((b) => b.layout.length);
    return (
      <div className="p-3 text-sm">
        <p className="text-xs text-zinc-500">Layout: board-side findings by block. Board-wide ones (KO-01, KO-12, KO-16) and DRC runs are in the feed.</p>
        {withItems.length === 0 && <p className="mt-2 text-zinc-500">No block has board-side findings.</p>}
        <ul className="mt-2 space-y-2">
          {withItems.map((b) => (
            <li key={b.key}>
              <span className="font-medium">{b.title}</span>
              <ul className="ml-3 mt-0.5 space-y-0.5 text-xs">
                {b.layout.map((f) => (
                  <li key={f.id}>
                    <button className="text-left hover:underline" onClick={() => onFinding(f.id)}>
                      <span className="font-mono">{f.id}</span> {f.title} {f.status !== "OPEN" && <span className="text-zinc-500">({f.status.toLowerCase()})</span>}
                    </button>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Functional blocks and their checks</caption>
      <tbody>
        {blocks.map((b) => (
          <Fragment key={b.key}>
            <tr
              onClick={() => setOpen(open === b.key ? null : b.key)}
              className="cursor-pointer border-b border-zinc-100 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-900"
            >
              <td className="px-3 py-1.5">
                <button className="text-left" aria-expanded={open === b.key}>{b.title}</button>
              </td>
              <td className="whitespace-nowrap px-2 text-zinc-500">{b.parts} parts</td>
              <td className="px-3 text-right">
                <span className={`whitespace-nowrap rounded px-1.5 py-0.5 text-xs ${b.pill.includes("failing") ? "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300" : b.pill.includes("blocked") ? "bg-violet-100 text-violet-800 dark:bg-violet-900/40 dark:text-violet-300" : "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-300"}`}>
                  {b.pill}
                </span>
              </td>
            </tr>
            {open === b.key && (
              <tr className="bg-zinc-50 text-xs dark:bg-zinc-900/60">
                <td colSpan={3} className="px-5 pt-1">
                  <button className="underline text-sky-700 dark:text-sky-400" onClick={() => guard(openReport("block", b.key))}>Block report PDF</button>
                </td>
              </tr>
            )}
            {open === b.key &&
              rows.map((c) => (
                <tr key={c.id} className="bg-zinc-50 text-xs dark:bg-zinc-900/60">
                  <td colSpan={3} className="px-5 py-1">
                    <button className="flex w-full gap-2 text-left hover:underline" onClick={() => onCheck(c.id)}>
                      <span className="w-14 shrink-0 font-mono">{c.id}</span>
                      <VerdictBadge v={c.status} />
                      <span className="truncate text-zinc-600 dark:text-zinc-400">{c.text}</span>
                    </button>
                  </td>
                </tr>
              ))}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}
