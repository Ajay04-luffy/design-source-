export type Verdict = "PASS" | "FAIL" | "NEEDS-REVIEW" | "BLOCKED" | "INFO" | "ERROR";

export type Evidence = {
  label: "TOOL-VERIFIED" | "DATASHEET-CITED" | "DESIGN-NOTE" | "AI-REASONING";
  tool?: string;
  run_id?: string;
  file?: string;
  page?: number;
  section?: string;
  match?: "exact" | "series";
  excerpt?: string;
};

export type Envelope = {
  verdict: Verdict;
  summary: string;
  data: any;
  evidence: Evidence[];
  explain_to_user: string;
  view_url?: string;
};

export type FeedItem = {
  kind: "finding" | "note" | "check_result" | "tool_run" | "lookup";
  scope?: "parts" | "board";
  target: string | null;
  id: string;
  verdict: Verdict;
  severity?: string;
  status?: string;
  check_id?: string;
  sims?: { id: number; name: string; verdict: string | null }[];
  title: string;
  note?: string;
  source?: string;
  group?: string | null;
  evidence: Evidence[];
  refs: string[];
  nets: string[];
  user?: string | null;
  role?: string | null;
  layout?: boolean;
  change?: string | null;
  via?: string;
  at: string;
  reviews: { user: string; role?: string | null; action: string; comment?: string; at: string }[];
  runs?: number;
  locations?: number;
  detail?: RunView | null;
};

export type TypeRow = { type: string; count: number | string; attention: number; benign: number; why: string };
export type RunView = {
  run_id: string;
  needs_attention: number;
  total: number;
  project_settings: { needs_attention: number; total: number };
  all_checks_on: Record<string, { total: number; needs_attention: number; benign: number; by_type: TypeRow[] }>;
  note?: string;
};

export class Unauthorized extends Error {}

export async function api<T = any>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    credentials: "same-origin",
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers || {}) },
  });
  if (r.status === 401) throw new Unauthorized((await r.json().catch(() => ({}))).detail || "login required");
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `${r.status} ${r.statusText}`);
  return r.json();
}

/** Open a report PDF: a verify run's own report, or a fresh check/board report. */
export async function openReport(kind: string, scope?: string) {
  const win = window.open("", "_blank");  // opened synchronously so popup blockers allow it
  try {
    let id: string | undefined;
    if (kind === "verify" && scope) id = (await api<ReportRow[]>(`/api/reports?kind=verify&scope=${encodeURIComponent(scope)}`))[0]?.id;
    if (!id) id = (await post<{ id: string }>("/api/reports", { kind, scope })).id;
    if (win) win.location.href = `/api/reports/${id}/pdf`;
  } catch (e) {
    win?.close();
    throw e;
  }
}

export type ReportRow = { id: string; kind: string; scope: string | null; title: string; counts: Record<string, number>; created_by: string; created_at: string };

export const post = <T = any>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
