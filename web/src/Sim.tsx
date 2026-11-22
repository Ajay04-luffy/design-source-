import { useCallback, useEffect, useRef, useState } from "react";
import { api, openReport, post } from "./api";
import { EvidenceLine, VerdictBadge } from "./Badges";

const btn = "rounded border border-zinc-300 px-2 py-1 text-sm hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800";
const card = "rounded-lg border border-zinc-200 p-3 text-sm dark:border-zinc-800";

type Criterion = { status: string; message: string; margin: number | null; estimates?: string[]; evidence?: any[] };
type ModelUsed = { id: string; kind: string; label?: string; validated: boolean; validation_runs?: string[]; unavailable?: string };
type ScenarioView = {
  id: number; name: string; state: string; spec_hash: string; spec: any; created_by: string; confirmed_by: string | null;
  run: null | { id: string; status: string; at: string; summary: any; waveforms?: { x: number[]; series: Record<string, number[]> } };
};

/** Simulation screen: scenario (editable while a draft), pass criteria, models used, interactive plot. */
export default function Sim({ id }: { id: string }) {
  const [v, setV] = useState<ScenarioView | null>(null);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const load = useCallback(() => {
    api<ScenarioView>(`/api/scenarios/${id}`).then((x) => {
      setV(x);
      setText(JSON.stringify(x.spec, null, 2));
    }).catch((e) => setErr(e.message));
  }, [id]);
  useEffect(load, [load]);
  if (!v) return <p className="p-4 text-sm">{err || "Loading…"}</p>;
  const sm = v.run?.summary ?? {};
  const verdict = v.run?.status === "done" ? sm.verdict ?? "NEEDS-REVIEW" : "INFO";
  const save = () => {
    setErr("");
    let spec;
    try {
      spec = JSON.parse(text);
    } catch (e: any) {
      return setErr("The scenario is not valid JSON: " + e.message);
    }
    fetch(`/api/scenarios/${id}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ spec }) })
      .then(async (r) => (r.ok ? load() : setErr((await r.json()).detail)))
      .catch((e) => setErr(e.message));
  };
  const run = () => {
    setErr("");
    post(`/api/scenarios/${id}/run`, { spec_hash: v.spec_hash })
      .then((r) => setMsg(`Confirmed and queued (job ${r.job}); reload in a minute.`))
      .catch((e) => setErr(e.message));
  };
  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex flex-wrap items-center gap-3 border-b border-zinc-200 px-4 py-2 dark:border-zinc-800">
        <a href="/" className="text-sm text-sky-700 underline dark:text-sky-400">← Review</a>
        <h1 className="font-semibold">Simulation {v.run ? v.run.id : `#${v.id}`}</h1>
        <span className="text-sm text-zinc-600 dark:text-zinc-400">{v.name}</span>
        <VerdictBadge v={verdict} />
        <span className="text-xs text-zinc-500">scenario {v.id} · {v.state} · hash {v.spec_hash}</span>
      </header>
      {err && <p role="alert" className="bg-red-50 px-4 py-1 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{err}</p>}
      {msg && <p aria-live="polite" className="bg-sky-50 px-4 py-1 text-sm text-sky-800 dark:bg-sky-950 dark:text-sky-300">{msg}</p>}
      <div className="grid flex-1 gap-3 p-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <section className="space-y-3">
          <div className={card}>
            <h2 className="mb-1 font-medium">Scenario</h2>
            <p className="mb-2 text-xs text-zinc-500">
              {v.state === "draft" ? "A draft: edit it, save, then confirm and run." : `Confirmed by ${v.confirmed_by}. Editing makes a new draft.`}
            </p>
            <label htmlFor="spec" className="sr-only">Scenario spec (JSON)</label>
            <textarea id="spec" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false}
              className="h-72 w-full rounded border border-zinc-300 bg-transparent p-2 font-mono text-xs dark:border-zinc-700" />
            <div className="mt-2 flex gap-2">
              <button className={btn} onClick={save}>Save draft</button>
              <button className={btn} onClick={run}>{v.state === "draft" ? "Confirm and run" : "Run again"}</button>
            </div>
          </div>
          <div className={card}>
            <h2 className="mb-1 font-medium">Pass criteria</h2>
            {(sm.criteria ?? []).length === 0 && <p className="text-xs text-zinc-500">{v.run ? "No limits in this scenario: measurements only." : "Not run yet."}</p>}
            <ul className="space-y-2">
              {(sm.criteria ?? []).map((c: Criterion, n: number) => (
                <li key={n}>
                  <div className="flex items-start gap-2"><VerdictBadge v={c.status} /><span>{c.message}</span></div>
                  {(c.estimates ?? []).length > 0 && <p className="mt-1 text-xs text-zinc-500">{c.estimates!.join(" · ")}</p>}
                  <ul className="mt-1 space-y-1">{(c.evidence ?? []).map((e: any, k: number) => <EvidenceLine key={k} e={e} />)}</ul>
                </li>
              ))}
            </ul>
            {sm.measurements && (
              <table className="mt-2 w-full text-xs">
                <thead className="text-left text-zinc-500"><tr><th className="font-normal">Measurement</th><th className="font-normal">Nominal</th><th className="font-normal">Worst-case range</th></tr></thead>
                <tbody>
                  {Object.entries(sm.measurements).map(([k, m]: [string, any]) => (
                    <tr key={k}><td className="font-mono">{k}</td><td>{fmt(m.nominal)}</td><td>{fmt(m.min)} … {fmt(m.max)}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <div className={card}>
            <h2 className="mb-1 font-medium">Models used</h2>
            <ul className="space-y-1">
              {(sm.models ?? []).map((m: ModelUsed) => (
                <li key={m.id} className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className={`rounded px-1 py-px font-mono text-[10px] ${m.kind === "vendor" ? "bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300" : "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-300"}`}>
                    {m.kind === "vendor" ? "Vendor" : "Behavioral"}
                  </span>
                  <span className="font-mono">{m.id}</span>
                  <span className={m.validated ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400"}>
                    {m.validated ? `validated (${(m.validation_runs ?? []).join(", ")})` : "not validated"}
                  </span>
                </li>
              ))}
              {(sm.models ?? []).length === 0 && <li className="text-xs text-zinc-500">Passive parts only.</li>}
            </ul>
          </div>
        </section>
        <section className={`${card} flex flex-col`}>
          <Plot waveforms={v.run?.waveforms} criteria={v.spec.criteria ?? []} measurements={v.spec.measurements ?? []} analysis={v.spec.analysis} />
          <p className="mt-2 text-xs text-zinc-500">How it was tested: {sm.how ?? "not run yet"}{sm.estimates?.length ? ` · ${sm.estimates.join(" · ")}` : ""}</p>
          <div className="mt-2 flex gap-2">
            <button className={btn} onClick={run} disabled={!v.run}>Run again</button>
            <button className={btn} onClick={() => document.getElementById("spec")?.focus()} title="Add variation.sweep_net and variation.sweep_values in the scenario, then save">
              Sweep a parameter
            </button>
            <button className={btn} disabled={!v.spec.check_ids?.length} onClick={() => openReport("check", v.spec.check_ids[0]).catch((e) => setErr(e.message))}>
              Report PDF
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}

function fmt(x: number | null | undefined) {
  return x === null || x === undefined ? "–" : Math.abs(x) >= 1e4 || (Math.abs(x) < 1e-2 && x !== 0) ? x.toExponential(3) : x.toPrecision(4);
}

/** Plotly chart of the stored waveforms, with each limit drawn as a red dashed line on the probe it applies to. */
function Plot({ waveforms, criteria, measurements, analysis }: { waveforms?: { x: number[]; series: Record<string, number[]> }; criteria: any[]; measurements: any[]; analysis: string }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!waveforms || !el.current) return;
    let alive = true;
    import("plotly.js-dist-min").then((Plotly: any) => {
      if (!alive || !el.current) return;
      const traces = Object.entries(waveforms.series).map(([name, y]) => ({ x: waveforms.x, y, name, mode: "lines", type: "scatter" }));
      const label = (p: any) => (p.v ? `v(${p.v})` : p.i ? `i(${p.i})` : p.name);
      const shapes: any[] = [];
      for (const c of criteria) {
        const m = measurements.find((mm: any) => mm.name === c.measurement);
        if (!m || !["maximum", "minimum", "final", "average"].includes(m.fn) || !(label(m.probe) in waveforms.series)) continue;
        for (const y of [c.min, c.max].filter((v: any) => v !== null && v !== undefined))
          shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, y0: y, y1: y, line: { color: "#dc2626", dash: "dash", width: 1.5 } });
      }
      const xlab = analysis.startsWith("ac") ? "frequency (Hz)" : analysis.startsWith("dc") ? "swept source (V)" : "time (s)";
      Plotly.newPlot(el.current, traces, { margin: { t: 20, r: 10, b: 45, l: 55 }, xaxis: { title: { text: xlab }, type: analysis.startsWith("ac") ? "log" : "linear" },
        shapes, legend: { orientation: "h" }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)" }, { responsive: true, displaylogo: false });
    });
    return () => { alive = false; };
  }, [waveforms, criteria, measurements, analysis]);
  if (!waveforms) return <p className="text-sm text-zinc-500">No waveforms yet: confirm and run the scenario.</p>;
  return <div ref={el} className="min-h-[420px] flex-1" aria-label="Simulation waveforms" />;
}
