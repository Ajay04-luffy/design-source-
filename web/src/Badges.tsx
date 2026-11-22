import { Evidence, Verdict } from "./api";

const VERDICT: Record<string, string> = {
  PASS: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300",
  FAIL: "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300",
  "NEEDS-REVIEW": "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-300",
  BLOCKED: "bg-violet-100 text-violet-800 dark:bg-violet-900/40 dark:text-violet-300",
  INFO: "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300",
  ERROR: "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300",
};
const VERDICT_TEXT: Record<string, string> = {
  PASS: "Pass", FAIL: "Fail", "NEEDS-REVIEW": "Needs review", BLOCKED: "Blocked", INFO: "Info", ERROR: "Error",
};

export function VerdictBadge({ v }: { v: Verdict | string }) {
  return (
    <span className={`shrink-0 rounded px-1.5 py-0.5 text-xs font-medium ${VERDICT[v] ?? VERDICT.INFO}`}>
      {VERDICT_TEXT[v] ?? v}
    </span>
  );
}

export function EvidenceLine({ e }: { e: Evidence }) {
  const ai = e.label === "AI-REASONING";
  const tone =
    e.label === "TOOL-VERIFIED"
      ? "bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300"
      : e.label === "DATASHEET-CITED"
        ? "bg-teal-100 text-teal-800 dark:bg-teal-900/40 dark:text-teal-300"
        : e.label === "DESIGN-NOTE"
          ? "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400"
          : "border border-dashed border-zinc-400 text-zinc-500 italic";
  const where =
    e.label === "TOOL-VERIFIED"
      ? `${e.tool} · ${e.run_id}`
      : e.label === "DATASHEET-CITED" || e.label === "DESIGN-NOTE"
        ? `${e.file}${e.page ? ` p. ${e.page}` : e.section ? ` (${e.section})` : ""}`
        : "";
  return (
    <li className={`flex flex-wrap items-baseline gap-1.5 text-xs ${ai ? "italic text-zinc-500" : ""}`}>
      <span
        className={`rounded px-1 py-px font-mono text-[10px] ${tone}`}
        title={e.label === "DESIGN-NOTE" ? "the designer's own document: context only, never proof of a pass" : undefined}
      >
        {e.label === "DESIGN-NOTE" ? "DESIGN-NOTE · context only" : e.label}
      </span>
      {e.match && (
        <span
          className={`rounded px-1 py-px text-[10px] ${e.match === "series" ? "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-300" : "bg-zinc-100 dark:bg-zinc-800"}`}
          title={e.match === "series" ? "series-level datasheet: not exact-part evidence" : "exact part number"}
        >
          {e.match === "series" ? "series match" : "exact part"}
        </span>
      )}
      <span className="font-mono text-zinc-500">{where}</span>
      {e.excerpt && <span className="text-zinc-700 dark:text-zinc-300">“{e.excerpt}”</span>}
    </li>
  );
}
