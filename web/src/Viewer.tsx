import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { boardViewer, Mark, selectOnBoard, selectOnSchematic, startOverlay } from "./kicanvas";

export type Highlight = { refs: string[]; nets: string[]; finding?: string | null; seq: number };

type Located = {
  refs: { ref: string; sheet: string | null; pcb: { x: number; y: number } | null }[];
  pads: { net: string; ref: string; pin: string; x: number; y: number }[];
  points: { x: number; y: number; net?: string; label?: string }[];
};

export default function Viewer({ highlight }: { highlight: Highlight }) {
  const [tab, setTab] = useState<"sch" | "pcb">("sch");
  const [pcbMounted, setPcbMounted] = useState(false); // the 24 MB board loads on first use only
  const [sheets, setSheets] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  const [loc, setLoc] = useState<Located | null>(null);
  const schRef = useRef<HTMLElement>(null);
  const pcbRef = useRef<HTMLElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const marks = useRef<Mark[]>([]);

  useEffect(() => {
    api<{ schematic: string[] }>("/api/sheets").then((r) => setSheets(r.schematic)).catch(() => setStatus("could not list sheets"));
  }, []);

  // resolve where the highlighted parts/nets are
  useEffect(() => {
    if (!highlight.refs.length && !highlight.nets.length && !highlight.finding) return setLoc(null);
    const q = new URLSearchParams({ refs: highlight.refs.join(","), nets: highlight.nets.join(","), finding: highlight.finding ?? "" });
    api<Located>(`/api/locate?${q}`)
      .then((l) => {
        setLoc(l);
        if (l.points.length && !l.refs.length) setTab("pcb"); // board locations only exist on the PCB
      })
      .catch(() => setLoc(null));
  }, [highlight]);

  useEffect(() => {
    marks.current = loc
      ? [
          ...loc.pads.map((p) => ({ x: p.x, y: p.y, kind: "pad" as const })),
          ...loc.refs.filter((r) => r.pcb).map((r) => ({ x: r.pcb!.x, y: r.pcb!.y, kind: "part" as const })),
          ...loc.points.map((p) => ({ x: p.x, y: p.y, kind: "point" as const, label: p.label })),
        ]
      : [];
  }, [loc]);

  // schematic: jump to the first part's sheet and select it
  useEffect(() => {
    if (tab !== "sch" || !loc?.refs.length || !schRef.current) return;
    const first = loc.refs.find((r) => r.sheet) ?? loc.refs[0];
    setStatus(`finding ${first.ref}…`);
    selectOnSchematic(schRef.current, first.ref, first.sheet).then((ok) =>
      setStatus(ok ? `${first.ref} on ${first.sheet}` : `${first.ref} not found on the schematic`),
    );
  }, [loc, tab, sheets]);

  // board: select the first part, overlay all parts and net pads
  useEffect(() => {
    if (tab !== "pcb") return;
    setPcbMounted(true);
    if (!pcbRef.current || !overlayRef.current) return;
    const stop = startOverlay(pcbRef.current, overlayRef.current, () => marks.current);
    let cancelled = false;
    if (loc && !loc.refs.length && loc.points.length) {
      setStatus("loading board…");
      boardViewer(pcbRef.current).then((v) => {
        if (!cancelled && v) setStatus(`rings mark ${loc.points.length} locations`);  // only once the board is drawn
      });
    } else if (loc?.refs.length) {
      setStatus("loading board…");
      boardViewer(pcbRef.current).then(async (v) => {
        if (cancelled || !v) return;
        const ok = await selectOnBoard(v, loc.refs[0].ref);
        if (cancelled) return;
        setStatus(ok ? `${loc.refs[0].ref} selected; rings mark ${loc.refs.length} parts, ${loc.pads.length} net pads` : "not found on the board");
      });
    }
    return () => {
      cancelled = true;
      stop();
    };
  }, [tab, loc, pcbMounted]);

  const label = tab === "sch" ? "hw/mainboard (22 sheets)" : "hw/v2/mainboard.kicad_pcb";
  return (
    <section className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b border-zinc-200 px-3 py-1.5 text-sm dark:border-zinc-800">
        {(["sch", "pcb"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`rounded px-2 py-0.5 ${tab === t ? "bg-zinc-200 font-medium dark:bg-zinc-700" : "text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"}`}
          >
            {t === "sch" ? "Schematic" : "PCB"}
          </button>
        ))}
        <span className="truncate font-mono text-xs text-zinc-500">{label}</span>
        <span className="ml-auto truncate text-xs text-zinc-500" aria-live="polite">
          {loc && (loc.refs.length || loc.pads.length || loc.points.length)
            ? [highlight.finding, [...loc.refs.slice(0, 6).map((r) => r.ref), ...highlight.nets.slice(0, 3)].join(", ") + (loc.refs.length > 6 ? "…" : ""), status]
                .filter(Boolean)
                .join(" · ")
            : status}
        </span>
      </div>
      <div className="relative min-h-0 flex-1">
        {sheets.length > 0 && (
          <kicanvas-embed
            ref={schRef}
            controls="basic"
            class={`absolute inset-0 ${tab === "sch" ? "" : "invisible"}`}
            style={{ width: "100%", height: "100%" }}
          >
            {sheets.map((f) => (
              <kicanvas-source key={f} src={`/api/files/sch/${f}`}></kicanvas-source>
            ))}
          </kicanvas-embed>
        )}
        {pcbMounted && (
          <kicanvas-embed
            ref={pcbRef}
            src="/api/files/pcb/mainboard.kicad_pcb"
            controls="basic"
            class={`absolute inset-0 ${tab === "pcb" ? "" : "invisible"}`}
            style={{ width: "100%", height: "100%" }}
          ></kicanvas-embed>
        )}
        <canvas ref={overlayRef} className={`pointer-events-none absolute inset-0 ${tab === "pcb" ? "" : "hidden"}`} />
      </div>
    </section>
  );
}

declare global {
  namespace JSX {
    interface IntrinsicElements {
      "kicanvas-embed": any;
      "kicanvas-source": any;
    }
  }
}
