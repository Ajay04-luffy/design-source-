import { useState } from "react";
import { FeedItem, post } from "./api";
import { EvidenceLine, VerdictBadge } from "./Badges";

const when = (at: string) => new Date(at).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });

export default function Feed({ items, onSelect, selected, reload }: {
  items: FeedItem[];
  onSelect: (i: FeedItem) => void;
  selected: string | null;
  reload: () => void;
}) {
  return (
    <ol className="space-y-2">
      {items.map((i) => (
        <li key={`${i.kind}:${i.id}:${i.at}`}>
          {i.kind === "lookup" ? <Lookup i={i} /> : <Card i={i} active={selected === i.target} onSelect={onSelect} reload={reload} />}
        </li>
      ))}
      {!items.length && <li className="text-sm text-zinc-500">Nothing in the feed yet.</li>}
    </ol>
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
  const canShow = i.refs.length > 0 || i.nets.length > 0;
  return (
    <article
      className={`rounded-lg border p-3 text-sm ${active ? "border-sky-400 ring-1 ring-sky-300 dark:border-sky-600" : "border-zinc-200 dark:border-zinc-800"}`}
    >
      <header className="flex items-start gap-2">
        <VerdictBadge v={i.verdict} />
        {i.check_id && <span className="shrink-0 font-mono text-xs text-zinc-500">{i.check_id}</span>}
        <span className="font-mono text-xs text-zinc-400">{i.kind === "finding" ? i.id : i.kind === "tool_run" ? "run" : "check"}</span>
        {i.status && i.status !== "OPEN" && <span className="text-xs text-zinc-500">· {i.status.toLowerCase()}</span>}
        <span className="ml-auto shrink-0 text-xs text-zinc-400">
          {i.user ? `${i.user} · ` : ""}
          {when(i.at)}
        </span>
      </header>
      <p className="mt-1.5">{i.title}</p>
      {i.note && <p className="mt-1 text-xs text-zinc-600 dark:text-zinc-400">{i.note}</p>}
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
              <span className="font-medium">{r.user}</span> {r.action === "comment" ? "commented" : `${r.action}ed`}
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
        {i.target && (
          <>
            <button onClick={() => act("accept")} className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-emerald-50 dark:border-zinc-700 dark:hover:bg-emerald-950">
              Accept
            </button>
            <button onClick={() => act("reject")} className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-red-50 dark:border-zinc-700 dark:hover:bg-red-950">
              Reject
            </button>
            <button onClick={() => setOpen(!open)} className="rounded border border-zinc-300 px-2 py-0.5 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800">
              Comment
            </button>
          </>
        )}
        <button disabled title="Reports arrive in Phase 2" className="rounded border border-zinc-200 px-2 py-0.5 text-zinc-400 dark:border-zinc-800">
          Report PDF
        </button>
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
