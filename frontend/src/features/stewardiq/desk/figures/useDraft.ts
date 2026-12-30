import { useState } from "react";
import { randomId } from "../../../../lib/randomId";
import type { WidgetChartType } from "../../../../components/charts/widget/figure";
import { moved, type WidgetWidth } from "../../../../components/charts/widget/grid";
import { useDashboards, type Dashboard, type StoredWidget } from "./api";
import { KINDS, type Kind } from "./content";

/** The dashboard that is open: a ready-made one or an own one. Changes stay in the browser until they are saved. */

export type BoardWidget = Pick<StoredWidget, "title" | "kind"> & { id: string; size: WidgetWidth; table: boolean; chart: WidgetChartType };
export type Place = "reports" | "companies";
const TRANSITION: Kind[] = ["emissions", "emissions_by_sector", "emissions_by_company"];
export const READY_MADE: Record<Place, Record<string, Kind[]>> = {
  reports: {
    "Overview": ["key_figures", "trend", "emissions", "by_sector", "by_region", "by_theme", "steps", "contacts"],
    "Transition and emissions": TRANSITION,
  },
  companies: { "Engagement list": ["trend", "emissions", "by_sector", "by_region", "by_theme"], "Transition and emissions": TRANSITION },
};
export const MOST_WIDGETS = 30; // the server takes no more

const newWidget = (kind: Kind): BoardWidget => ({ id: randomId(), kind, table: false, ...KINDS[kind] });
export const fromStored = ({ title, kind, size = 3, table = false, chart = "bar" }: StoredWidget): BoardWidget =>
  ({ id: randomId(), title, kind, size, ...(chart === "table" ? { table: true, chart: KINDS[kind].chart } : { table, chart }) });
export const stored = ({ id: _, ...widget }: BoardWidget): StoredWidget => widget;

export type Draft = { /** The name of a ready-made dashboard or the id of an own one. */ key: string; title: string; own?: Dashboard; widgets: BoardWidget[]; edited: boolean };

export function useDraft(place: Place, asked: string | null, go: (key: string | null) => void) {
  const own = useDashboards();
  const [draft, setDraft] = useState<Draft | null>(null);
  const first = Object.keys(READY_MADE[place])[0];
  const opened = (key: string): Draft | null => {
    const kinds = READY_MADE[place][key];
    if (kinds) return { key, title: key, widgets: kinds.map(newWidget), edited: false };
    const saved = own.data?.find((d) => d.id === key);
    return saved ? { key, title: saved.title, own: saved, widgets: saved.widgets.map(fromStored), edited: false } : null;
  };
  const key = asked ?? first;
  // The widgets get their ids when a dashboard is opened, so what was opened is kept from the first render on.
  if (draft?.key !== key) {
    const next = opened(key) ?? (own.isPending ? null : { ...opened(first)!, key }); // a removed one: the first ready-made one stands in
    if (next) setDraft(next);
  }
  const current = draft?.key === key ? draft : null;
  const change = (widgets: BoardWidget[]) => current && setDraft({ ...current, widgets, edited: true });
  return {
    draft: current, own: own.data ?? [], first, change,
    open: (next: string) => { setDraft(null); go(next === first ? null : next); },
    /** Puts a new widget at the end and gives its id. */
    add: (kind: Kind) => { const w = newWidget(kind); change([...current!.widgets, w]); return w.id; },
    replace: (id: string, part: Partial<BoardWidget>) => change(current!.widgets.map((w) => (w.id === id ? { ...w, ...part } : w))),
    move: (id: string, by: number) => change(moved(current!.widgets, id, current!.widgets.findIndex((w) => w.id === id) + by)),
    remove: (id: string) => change(current!.widgets.filter((w) => w.id !== id)),
    saved: (dashboard: Dashboard) => {
      setDraft({ ...current!, key: dashboard.id, title: dashboard.title, own: dashboard, edited: false });
      go(dashboard.id);
    },
  };
}
export type Board = ReturnType<typeof useDraft>;
