import { useCallback, useEffect, useState } from "react";
import { api, post } from "./api";

const btn = "rounded border border-zinc-300 px-2 py-0.5 text-xs hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800";

/** Design targets: limits no datasheet states. Results against a target are NEEDS-REVIEW until the reviewer approves it. */
export default function Targets() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState<Record<string, string>>({});
  const load = useCallback(() => api("/api/targets").then(setD).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!d) return <p className="p-4 text-sm">{err || "Loading…"}</p>;
  const decide = (id: string, action: string) =>
    post(`/api/targets/${id}`, { action, comment: note[id] }).then(load).catch((e) => setErr(e.message));
  return (
    <main className="mx-auto max-w-4xl p-4">
      <a href="/" className="text-sm text-sky-700 underline dark:text-sky-400">← Review</a>
      <h1 className="mt-2 text-lg font-semibold">Design targets</h1>
      <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
        Limits that no datasheet states. A result against a target stays “needs review” until {d.approvers.join(", ")} approves it.
        {d.can_approve ? "" : " You can read the targets; approval is the reviewer's."}
      </p>
      {err && <p role="alert" className="mt-2 text-sm text-red-700">{err}</p>}
      <ul className="mt-4 space-y-3">
        {d.targets.map((t: any) => (
          <li key={t.id} className="rounded-lg border border-zinc-200 p-3 text-sm dark:border-zinc-800">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono">{t.id}</span>
              <span className={`rounded px-1.5 py-0.5 text-xs ${t.decision?.action === "accept" ? "bg-emerald-100 text-emerald-800" : t.decision?.action === "reject" ? "bg-red-100 text-red-800" : "bg-amber-100 text-amber-900"}`}>
                {t.decision ? `${t.decision.action === "accept" ? "approved" : "rejected"} by ${t.decision.user}` : "pending approval"}
              </span>
            </div>
            <p className="mt-1"><span className="text-zinc-500">Limit:</span> <span className="font-mono text-xs">{JSON.stringify(t.limit)}</span> · {t.applies_to}</p>
            <p className="mt-1 text-zinc-700 dark:text-zinc-300"><span className="text-zinc-500">Reason:</span> {t.reason}</p>
            {t.history.length > 0 && (
              <ul className="mt-1 border-l-2 border-zinc-200 pl-2 text-xs dark:border-zinc-700">
                {t.history.map((h: any, n: number) => <li key={n}>{h.user} {h.action}{h.comment ? `: ${h.comment}` : ""} <span className="text-zinc-400">{new Date(h.at).toLocaleString()}</span></li>)}
              </ul>
            )}
            {d.can_approve && (
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                <label className="sr-only" htmlFor={`n-${t.id}`}>Comment</label>
                <input id={`n-${t.id}`} value={note[t.id] ?? ""} onChange={(e) => setNote({ ...note, [t.id]: e.target.value })}
                  placeholder="Comment (optional)" className="flex-1 rounded border border-zinc-300 bg-transparent px-2 py-0.5 text-xs dark:border-zinc-700" />
                <button className={btn} onClick={() => decide(t.id, "accept")}>Approve</button>
                <button className={btn} onClick={() => decide(t.id, "reject")}>Reject</button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </main>
  );
}
