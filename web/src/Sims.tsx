import { useCallback, useEffect, useState } from "react";
import { api, post } from "./api";
import { VerdictBadge } from "./Badges";

const btn = "rounded border border-zinc-300 px-2 py-1 text-sm hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800";

type Row = {
  id: number; name: string; check_ids: string[]; status: string; verdict: string | null; run_id: string | null;
  models: { id: string; kind: string; validated: boolean | null }[]; created_by: string; created_at: string;
};
type Template = { id: string; title: string; available: boolean; why?: string };

/** All scenarios and their runs, filterable by check and block; "New simulation" starts a draft from a bench template. */
export default function Sims() {
  const q = new URLSearchParams(location.search);
  const [check, setCheck] = useState(q.get("check") ?? "");
  const [block, setBlock] = useState(q.get("block") ?? "");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [blocks, setBlocks] = useState<{ key: string; title: string }[]>([]);
  const [templates, setTemplates] = useState<Template[] | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const load = useCallback(() => {
    const p = new URLSearchParams();
    if (check.trim()) p.set("check", check.trim());
    if (block) p.set("block", block);
    api<Row[]>(`/api/scenarios?${p}`).then(setRows).catch((e) => setErr(e.message));
  }, [check, block]);
  useEffect(load, [load]);
  useEffect(() => { api("/api/blocks").then((b: any[]) => setBlocks(b.map((x) => ({ key: x.key, title: x.title })))).catch(() => {}); }, []);
  const create = (tid: string) => {
    setBusy(tid);
    setErr("");
    post<{ id: number }>("/api/scenarios", { template: tid })
      .then((r) => { location.href = `/sim/${r.id}`; })
      .catch((e) => setErr(e.message))
      .finally(() => setBusy(""));
  };
  return (
    <main className="mx-auto max-w-6xl p-4">
      <a href="/" className="text-sm text-sky-700 underline dark:text-sky-400">← Review</a>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">Simulations</h1>
        <button className={btn} onClick={() => (templates ? setTemplates(null) : api<Template[]>("/api/sim-templates").then(setTemplates).catch((e) => setErr(e.message)))}>
          New simulation
        </button>
      </div>
      {templates && (
        <section aria-label="Bench templates" className="mt-3 rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
          <p className="mb-2 text-sm text-zinc-600 dark:text-zinc-400">Pick a bench. It opens as a draft: edit the bindings in the scenario card, then confirm and run.</p>
          <ul className="grid gap-2 sm:grid-cols-2">
            {templates.map((t) => (
              <li key={t.id}>
                <button className={`${btn} w-full text-left`} disabled={!t.available || !!busy} onClick={() => create(t.id)} title={t.why}>
                  {busy === t.id ? "Building from the design…" : t.title}
                  {!t.available && <span className="block text-xs text-zinc-500">Unavailable: {t.why}</span>}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor="f-check">Check</label>
        <input id="f-check" value={check} onChange={(e) => setCheck(e.target.value)} placeholder="e.g. PWR-16"
          className="w-28 rounded border border-zinc-300 bg-transparent px-2 py-0.5 dark:border-zinc-700" />
        <label htmlFor="f-block">Block</label>
        <select id="f-block" value={block} onChange={(e) => setBlock(e.target.value)} className="rounded border border-zinc-300 bg-transparent px-1 py-0.5 dark:border-zinc-700">
          <option value="">all blocks</option>
          {blocks.map((b) => <option key={b.key} value={b.key}>{b.title}</option>)}
        </select>
      </div>
      {err && <p role="alert" className="mt-2 text-sm text-red-700">{err}</p>}
      <table className="mt-3 w-full text-sm">
        <caption className="sr-only">Scenarios and runs</caption>
        <thead className="text-left text-xs text-zinc-500">
          <tr><th className="font-normal">Scenario</th><th className="font-normal">Checks</th><th className="font-normal">Status</th><th className="font-normal">Verdict</th><th className="font-normal">Models</th><th className="font-normal">Created</th></tr>
        </thead>
        <tbody>
          {(rows ?? []).map((r) => (
            <tr key={r.id} className="border-t border-zinc-100 align-top dark:border-zinc-800">
              <td className="py-1 pr-2"><a className="text-sky-700 underline dark:text-sky-400" href={`/sim/${r.id}`}>{r.name}</a></td>
              <td className="pr-2 font-mono text-xs">{r.check_ids.join(", ")}</td>
              <td className="pr-2">{r.status}</td>
              <td className="pr-2">{r.verdict ? <VerdictBadge v={r.verdict} /> : <span className="text-xs text-zinc-500">–</span>}</td>
              <td className="pr-2 text-xs">
                {r.models.map((m) => (
                  <span key={m.id} className="mr-1 whitespace-nowrap">
                    {m.id} <span className="text-zinc-500">({m.kind === "vendor" ? "vendor" : m.kind === "forced" ? "chosen" : "behavioral"}{m.validated === false ? ", not validated" : ""})</span>
                  </span>
                ))}
              </td>
              <td className="text-xs text-zinc-500">{r.created_by} · {new Date(r.created_at).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" })}</td>
            </tr>
          ))}
          {rows && rows.length === 0 && <tr><td colSpan={6} className="py-2 text-zinc-500">No scenarios match.</td></tr>}
        </tbody>
      </table>
    </main>
  );
}
