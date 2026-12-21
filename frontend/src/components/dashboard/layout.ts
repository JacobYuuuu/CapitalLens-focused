/** Dashboard layout: which widgets show, in what order, and how wide. Saved in this browser. */
export type Width = "third" | "twoThirds" | "full";
export interface WidgetSpec { id: string; label: string; width: Width; minWidth?: Width }
export interface LayoutItem { id: string; visible: boolean; width: Width }

export const WIDGETS: WidgetSpec[] = [
  { id: "kpis", label: "Key figures", width: "full", minWidth: "full" },
  { id: "market", label: "Market performance chart", width: "twoThirds", minWidth: "twoThirds" },
  { id: "watchlist", label: "Watchlist", width: "third" },
  { id: "sectors", label: "Sector heatmap", width: "twoThirds", minWidth: "twoThirds" },
  { id: "allocation", label: "Portfolio allocation", width: "third" },
  { id: "recent", label: "Recent research & valuations", width: "twoThirds" },
  { id: "alerts", label: "Alerts", width: "third" },
  { id: "coverage", label: "Coverage universe table", width: "full", minWidth: "twoThirds" },
];
export const DEFAULT_LAYOUT: LayoutItem[] = WIDGETS.map((w) => ({ id: w.id, visible: true, width: w.width }));
const ORDER: Width[] = ["third", "twoThirds", "full"];

/** Merge a saved layout with the current widget set: drop unknown widgets, append new ones, respect minimum widths. */
export function normalize(saved: LayoutItem[] | null | undefined): LayoutItem[] {
  const known = new Map(WIDGETS.map((w) => [w.id, w]));
  const out: LayoutItem[] = [];
  for (const item of saved ?? []) {
    const spec = known.get(item.id);
    if (!spec || out.some((o) => o.id === item.id)) continue;
    const width = ORDER.includes(item.width) ? item.width : spec.width;
    out.push({ id: item.id, visible: item.visible !== false, width: spec.minWidth && ORDER.indexOf(width) < ORDER.indexOf(spec.minWidth) ? spec.minWidth : width });
  }
  for (const w of WIDGETS) if (!out.some((o) => o.id === w.id)) out.push({ id: w.id, visible: true, width: w.width });
  return out;
}

export function move(layout: LayoutItem[], id: string, dir: -1 | 1): LayoutItem[] {
  const i = layout.findIndex((x) => x.id === id);
  const j = i + dir;
  if (i < 0 || j < 0 || j >= layout.length) return layout;
  const next = [...layout];
  [next[i], next[j]] = [next[j], next[i]];
  return next;
}

export const allowedWidths = (id: string): Width[] => {
  const min = WIDGETS.find((w) => w.id === id)?.minWidth ?? "third";
  return ORDER.slice(ORDER.indexOf(min));
};

/** Grid classes: 1 column on phones, 2 on laptops (a third becomes half), 3 on wide screens. */
export const SPAN: Record<Width, string> = {
  third: "lg:col-span-1 xl:col-span-1",
  twoThirds: "lg:col-span-2 xl:col-span-2",
  full: "lg:col-span-2 xl:col-span-3",
};
