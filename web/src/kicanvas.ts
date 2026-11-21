// Drives KiCanvas internals (undocumented; verified against the vendored build, see public/kicanvas/README.txt).
// Board net highlighting is our own overlay: KiCanvas does not parse KiCad 10 pad nets.

export function findDeep(root: Element | ShadowRoot | null, selector: string, depth = 0): any {
  if (!root || depth > 8) return null;
  const hit = root.querySelector?.(selector);
  if (hit) return hit;
  for (const el of Array.from(root.querySelectorAll?.("*") ?? [])) {
    if ((el as Element).shadowRoot) {
      const h = findDeep((el as Element).shadowRoot!, selector, depth + 1);
      if (h) return h;
    }
  }
  return null;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function waitFor<T>(get: () => T | null | undefined, ms = 20000): Promise<T | null> {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const v = get();
    if (v) return v;
    await sleep(150);
  }
  return null;
}

export async function selectOnSchematic(embed: Element, ref: string, sheet: string | null): Promise<boolean> {
  const app = await waitFor(() => findDeep(embed.shadowRoot || embed, "kc-schematic-app"));
  const project = app && (await waitFor(() => app.project));
  if (!project) return false;
  const viewer = () => findDeep(embed.shadowRoot || embed, "kc-schematic-viewer")?.viewer;
  // the project's own initial load can switch back to the root sheet after us: re-apply until the sheet sticks
  const end = Date.now() + 30000;
  while (Date.now() < end) {
    const v = viewer();
    if (sheet && v?.schematic?.filename !== sheet) {
      const page = [...project.pages()].find((p: any) => p.filename === sheet);
      if (!page) return false;
      project.set_active_page(page);
      await sleep(500);
      continue;
    }
    if (!v?.loaded?.isOpen) {
      await sleep(200);
      continue;
    }
    if (await selectSticky(viewer, ref, 3000)) return true;
  }
  return false;
}

/** Select and zoom, then confirm the selection survived: a sheet/board load that finishes later clears it. */
async function selectSticky(getViewer: () => any, ref: string, ms = 10000): Promise<boolean> {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const v = getViewer();
    try {
      if (v && !v.selected) {
        v.select(ref);
        v.zoom_to_selection?.();
      }
    } catch {
      return false; // the viewer has no such item on this sheet/board
    }
    await sleep(400);
    if (getViewer()?.selected) {
      await sleep(400);
      if (getViewer()?.selected) return true;
    }
  }
  return false;
}

export async function boardViewer(embed: Element): Promise<any> {
  return waitFor(() => {
    const v = findDeep(embed.shadowRoot || embed, "kc-board-viewer")?.viewer;
    // after loading, the viewer fits the board and clears any selection: select only once its barrier is open
    return v?.board && v.loaded?.isOpen ? v : null;
  }, 120000);
}

export function selectOnBoard(v: any, ref: string): Promise<boolean> {
  return selectSticky(() => v, ref);
}

export type Mark = { x: number; y: number; kind: "pad" | "part" | "point"; label?: string };

/** Draws rings at board coordinates over the board canvas, following pan and zoom. Returns a stop function. */
export function startOverlay(embed: Element, overlay: HTMLCanvasElement, marks: () => Mark[]): () => void {
  let raf = 0;
  const draw = () => {
    raf = requestAnimationFrame(draw);
    const ve = findDeep(embed.shadowRoot || embed, "kc-board-viewer");
    const v = ve?.viewer;
    const canvas: HTMLCanvasElement | null = ve?.shadowRoot?.querySelector("canvas") ?? ve?.querySelector?.("canvas");
    const ctx = overlay.getContext("2d");
    if (!ctx) return;
    const host = overlay.parentElement!.getBoundingClientRect();
    if (overlay.width !== host.width || overlay.height !== host.height) {
      overlay.width = host.width;
      overlay.height = host.height;
    }
    ctx.clearRect(0, 0, overlay.width, overlay.height);
    if (!v?.viewport?.camera || !canvas) return;
    const c = canvas.getBoundingClientRect();
    for (const m of marks()) {
      const p = v.viewport.camera.world_to_screen({ x: m.x, y: m.y });
      const x = p.x + c.left - host.left;
      const y = p.y + c.top - host.top;
      if (x < -20 || y < -20 || x > overlay.width + 20 || y > overlay.height + 20) continue;
      ctx.beginPath();
      ctx.lineWidth = m.kind === "pad" ? 2 : 3;
      ctx.strokeStyle = m.kind === "part" ? "#f59e0b" : m.kind === "point" ? "#ef4444" : "#22d3ee";
      ctx.arc(x, y, m.kind === "pad" ? 7 : m.kind === "point" ? 11 : 14, 0, Math.PI * 2);
      ctx.stroke();
    }
  };
  draw();
  return () => cancelAnimationFrame(raf);
}
