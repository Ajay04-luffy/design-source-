import { useState } from "react";
import { FeedItem, openReport, post, RunView } from "./api";
import { EvidenceLine, VerdictBadge } from "./Badges";

const when = (at: string) => new Date(at).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });

export default function Feed({ items, onSelect, selected, reload }: {
  items: FeedItem[];
  onSelect: (i: FeedItem) => void;
  selected: string | null;
  reload: () => void;
}) {
  const notes = items.filter((i) => i.kind === "note");
  const rule = items.filter((i) => i.group === "rule");
  const rest = items.filter((i) => i.kind !== "note" && i.group !== "rule");
  const verify = rest.find((i) => i.kind === "tool_run" && i.id.startsWith("verify-"));
  const group = (title: string, list: FeedItem[]) =>
    list.length > 0 && (
      <li key={title}>
        <details className="rounded-lg border border-zinc-200 p-3 text-sm dark:border-zinc-800">
          <summary className="cursor-pointer text-zinc-600 dark:text-zinc-400">{title} ({list.length})</summary>
          <ol className="mt-2 space-y-2">
            {list.map((i) => (
              <li key={i.id}>
                <Card i={i} active={selected === i.target} onSelect={onSelect} reload={reload} />
              </li>
            ))}
          </ol>
        </details>
      </li>
    );
  return (
    <ol className="space-y-2">
      {rest.flatMap((i) => [
        <li key={`${i.kind}:${i.id}:${i.at}`}>
          {i.kind === "lookup" ? <Lookup i={i} /> : <Card i={i} active={selected === i.target} onSelect={onSelect} reload={reload} />}
        </li>,
        i === verify && group("Rule findings", rule),
      ])}
      {!verify && group("Rule findings", rule)}
      {group("Ingest notes", notes)}
      {!items.length && <li className="text-sm text-zinc-500">Nothing in the feed yet.</li>}
    </ol>
  );
}

function RunBreakdown({ r }: { r: RunView }) {
  return (
    <details className="mt-2 text-xs">
      <summary className="cursor-pointer text-zinc-600 dark:text-zinc-400">
        Breakdown: {r.needs_attention} need attention of {r.total} (all checks on) · project settings:{" "}
        {r.project_settings.needs_attention} of {r.project_settings.total}
      </summary>
      {Object.entries(r.all_checks_on).map(([group, g]) => (
        <table key={group} className="mt-2 w-full">
          <caption className="text-left font-medium">
            {group}: {g.needs_attention} need attention, {g.benign} known-benign, {g.total} total
          </caption>
          <thead className="text-left text-zinc-500">
            <tr><th className="font-normal">Type</th><th className="font-normal">Count</th><th className="font-normal">Attention</th><th className="font-normal">Why</th></tr>
          </thead>
          <tbody>
            {[...g.by_type].sort((a, b) => b.attention - a.attention).map((t) => (
              <tr key={t.type} className={t.attention ? "text-red-700 dark:text-red-400" : "text-zinc-500"}>
                <td className="pr-2 font-mono">{t.type}</td>
                <td className="pr-2">{t.count}</td>
                <td className="pr-2">{t.attention}</td>
                <td>{t.why}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </details>
  );
}

function Lookup({ i }: { i: FeedItem }) {
  return (
    <div className="truncate rounded px-2 py-1 font-mono text-xs text-zinc-400 dark:text-zinc-500" title={i.title}>
      {when(i.at)} · {i.user} · {i.title}
    </div>
  );
}

function Card({ i, active, onSelect, reload }: { i: FeedItem; active: boolean; onSelect: (i: FeedItem) => void; reload: () => void }) {
  const [comment, setComment] = useState("");
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState("");
  const act = async (action: string) => {
    setErr("");
    try {
      await post(`/api/review/${encodeURIComponent(i.target!)}`, { action, comment: action === "comment" ? comment : undefined });
      setComment("");
      setOpen(false);
      reload();
    } catch (e: any) {
      setErr(e.message);
    }
  };
  const canShow = i.refs.length > 0 || i.nets.length > 0 || (i.locations ?? 0) > 0;
  return (
    <article
      className={`rounded-lg border p-3 text-sm ${active ? "border-sky-400 ring-1 ring-sky-300 dark:border-sky-600" : "border-zinc-200 dark:border-zinc-800"}`}
    >
      <header className="flex items-start gap-2">
        <VerdictBadge v={i.verdict} />
        {i.check_id && <span className="shrink-0 font-mono text-xs text-zinc-500">{i.check_id}</span>}
        <span className="font-mono text-xs text-zinc-400">
          {i.kind === "finding" || i.kind === "note" ? i.id : i.kind === "tool_run" ? "run" : "check"}
          {i.scope === "board" ? " · board-level" : ""}
        </span>
        {i.status && i.status !== "OPEN" && <span className="text-xs text-zinc-500">· {i.status.toLowerCase()}</span>}
        {i.change && (
          <span className={`rounded px-1 text-xs ${i.change.startsWith("fixed") ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300" : "bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300"}`}>
            {i.change}
          </span>
        )}
        <span className="ml-auto shrink-0 text-xs text-zinc-400">
          {i.user ? `${i.user}${i.role ? ` (${i.role})` : ""} · ` : ""}
          {when(i.at)}
        </span>
      </header>
      <p className="mt-1.5">{i.title}</p>
      {i.note && <p className="mt-1 text-xs text-zinc-600 dark:text-zinc-400">{i.note}</p>}
      {(i.sims ?? []).length > 0 && (
        <p className="mt-1 text-xs">
          Simulations:{" "}
          {i.sims!.map((x) => <a key={x.id} href={`/sim/${x.id}`} className="text-sky-700 underline dark:text-sky-400" style={{ marginRight: 8 }}>{x.name}</a>)}
        </p>
      )}
      {i.detail && i.detail.all_checks_on && <RunBreakdown r={i.detail} />}
      {(i.runs ?? 0) > 1 && (
        <p className="mt-1 text-xs text-zinc-500">
          Latest of {i.runs} {i.kind === "tool_run" ? "runs" : "results"}; earlier ones are kept in the history.
        </p>
      )}
      {i.evidence.length > 0 ? (
        <ul className="mt-2 space-y-1">
          {i.evidence.map((e, n) => (
            <EvidenceLine key={n} e={e} />
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-xs italic text-zinc-500">No tool run or citation backs this item yet.</p>
      )}
      {i.reviews.length > 0 && (
        <ul className="mt-2 space-y-0.5 border-l-2 border-zinc-200 pl-2 text-xs dark:border-zinc-700">
          {i.reviews.map((r, n) => (
            <li key={n}>
              <span className="font-medium">{r.user}</span>{r.role && <span className="text-zinc-500"> ({r.role})</span>} {r.action === "comment" ? "commented" : `${r.action}ed`}
              {r.comment ? `: ${r.comment}` : ""} <span className="text-zinc-400">{when(r.at)}</span>
            </li>
          ))}
        </ul>
      )}
      <footer className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
        {canShow && (
          <button onClick={() => onSelect(i)} className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800">
            Show in viewer
          </button>
        )}
        {i.target && i.kind !== "note" && (
          <>
            <button onClick={() => act("accept")} className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-emerald-50 dark:border-zinc-700 dark:hover:bg-emerald-950">
              Accept
            </button>
            <button onClick={() => act("reject")} className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-red-50 dark:border-zinc-700 dark:hover:bg-red-950">
              Reject
            </button>
          </>
        )}
        {i.target && (
          <button onClick={() => setOpen(!open)} className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800">
            Comment
          </button>
        )}
        {(i.check_id || (i.kind === "tool_run" && i.id.startsWith("verify-"))) && (
          <button
            onClick={() => (i.check_id ? openReport("check", i.check_id) : openReport("verify", i.id)).catch((e) => setErr(e.message))}
            className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
          >
            Report PDF
          </button>
        )}
        {err && <span className="text-red-600">{err}</span>}
      </footer>
      {open && (
        <form
          className="mt-2 flex gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            act("comment");
          }}
        >
          <label className="sr-only" htmlFor={`c-${i.target}`}>Comment</label>
          <input
            id={`c-${i.target}`}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            className="flex-1 rounded border border-zinc-300 bg-transparent px-2 py-1 text-xs dark:border-zinc-700"
            placeholder="Your comment"
          />
          <button className="rounded bg-zinc-800 px-2 py-1 text-xs text-white dark:bg-zinc-200 dark:text-zinc-900">Save</button>
        </form>
      )}
    </article>
  );
}
