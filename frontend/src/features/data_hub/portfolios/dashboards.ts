// The dashboards of the Overview: three ready-made ones and those people have saved, shared by everybody (spec
// portfolios-workspace, decision 7). The portfolio is not part of a dashboard, so each works for every portfolio.
import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import type { PortfolioWidget } from "./widgets";
import { storing } from "../../../lib/storing";

export type SavedDashboard = S["PortfolioDashboard"];

type Defaults = "id" | "title" | "group" | "measure" | "chart";
const widget = (own: Pick<PortfolioWidget, Defaults> & Partial<PortfolioWidget>): PortfolioWidget => ({ show: "chart", split_by: null, width: 3, ...own });

export const READY_MADE: { name: string; widgets: PortfolioWidget[] }[] = [
  {
    name: "Overview",
    widgets: [
      widget({ id: "o1", title: "Sector allocation", group: "sector", measure: "weight", chart: "ranking" }),
      widget({ id: "o2", title: "Regional allocation", group: "region", measure: "weight", chart: "donut" }),
      widget({ id: "o3", title: "Top holdings", group: "company", measure: "weight", chart: "ranking" }),
      widget({ id: "o4", title: "Largest financed emissions", group: "company", measure: "financed_emissions", chart: "lollipop" }),
    ],
  },
  {
    name: "ESG and climate",
    widgets: [
      widget({ id: "d1", title: "ESG score by sector", group: "sector", measure: "esg", chart: "ranking" }),
      widget({ id: "d2", title: "Exposure to ESG criteria", group: "esg_criterion", measure: "weight", chart: "ranking" }),
      widget({ id: "d3", title: "ESG score against carbon intensity", group: "company", measure: "weight", chart: "scatter", width: 6 }),
      widget({ id: "d4", title: "Transition grades", group: "transition_grade", measure: "weight", chart: "waffle" }),
      widget({ id: "d5", title: "WACI by sector", group: "sector", measure: "waci", chart: "bar" }),
      widget({ id: "d6", title: "Where the financed emissions come from", group: "sector", measure: "financed_emissions", chart: "heatmap", split_by: "region", width: 6 }),
    ],
  },
  {
    name: "Concentration",
    widgets: [
      widget({ id: "c1", title: "Every position by weight", group: "company", measure: "weight", chart: "treemap", width: 6 }),
      widget({ id: "c2", title: "Regions, one square per 1 %", group: "region", measure: "weight", chart: "waffle" }),
      widget({ id: "c3", title: "Countries", group: "country", measure: "weight", chart: "ranking" }),
      widget({ id: "c4", title: "Sectors within each region", group: "region", measure: "weight", chart: "stacked", split_by: "sector", width: 6 }),
    ],
  },
];

const newId = () => crypto.randomUUID().slice(0, 8);
export const addedWidget = (): PortfolioWidget => widget({ id: newId(), title: "Weight by region", group: "region", measure: "weight", chart: "bar" });
export const copyOf = (original: PortfolioWidget): PortfolioWidget => ({ ...original, id: newId() });

const PATH = "/api/portfolio/workspace/{kind}";
const DASHBOARDS = { kind: "dashboards" } as const;
/** Not under "portfolios": a new holdings file changes no dashboard. */
export const dashboardsQuery = {
  queryKey: ["portfolio-dashboards"] as const,
  queryFn: () => typedApi.GET(PATH, { params: { path: DASHBOARDS } }).then((r) => unwrap(r) as SavedDashboard[]),
};
export const saveDashboard = ({ id, ...body }: SavedDashboard) =>
  storing(() => typedApi.PUT(`${PATH}/{document_id}`, { params: { path: { ...DASHBOARDS, document_id: id } }, body }).then((r) => unwrap(r)));
export const deleteDashboard = (id: string) =>
  storing(() => typedApi.DELETE(`${PATH}/{document_id}`, { params: { path: { ...DASHBOARDS, document_id: id } } }).then((r) => unwrap(r)));

/** The dashboard on the screen. `id` is null for a ready-made one and for one that was never saved. */
export type OpenDashboard = { id: string | null; name: string; widgets: PortfolioWidget[]; edited: boolean };
export const NEW_DASHBOARD: OpenDashboard = { id: null, name: "New dashboard", widgets: [], edited: false };
export const opened = (dashboard: { id?: string; name: string; widgets: PortfolioWidget[] }): OpenDashboard =>
  ({ id: dashboard.id ?? null, name: dashboard.name, widgets: dashboard.widgets, edited: false });
const OPEN = ["portfolio-open-dashboard"];
/** The open dashboard, kept with the loaded data: a person who leaves the page finds the changes again. */
export function useOpenDashboard() {
  const client = useQueryClient();
  const [dashboard, setDashboard] = useState(() => client.getQueryData<OpenDashboard>(OPEN) ?? opened(READY_MADE[0]));
  const open = (next: OpenDashboard) => {
    setDashboard(next);
    client.setQueryDefaults(OPEN, { gcTime: Infinity });
    client.setQueryData(OPEN, next);
  };
  return [dashboard, open] as const;
}
export const isReadyMade = (name: string) => READY_MADE.some((d) => d.name === name);

/** The widgets of a view other than the Overview. Their order is kept in this browser, everything else until the page is left. */
const VIEW_WIDGETS = {
  allocation: [
    widget({ id: "a", title: "By sector", group: "sector", measure: "weight", chart: "ranking", width: 6 }),
    widget({ id: "a2", title: "Sector by region", group: "sector", measure: "weight", chart: "heatmap", split_by: "region", width: 6 }),
  ],
  esg: [
    widget({ id: "e1", title: "Scores, weighted", group: "esg_score", measure: "esg", chart: "bar" }),
    widget({ id: "e2", title: "Exposure to ESG criteria", group: "esg_criterion", measure: "weight", chart: "ranking" }),
    widget({ id: "e3", title: "Transition grade", group: "transition_grade", measure: "weight", chart: "bar" }),
    widget({ id: "e4", title: "Lowest ESG scores", group: "company", measure: "esg", chart: "ranking" }),
  ],
  emissions: [
    widget({ id: "f1", title: "By sector", group: "sector", measure: "financed_emissions", chart: "ranking" }),
    widget({ id: "f2", title: "By region", group: "region", measure: "financed_emissions", chart: "donut" }),
    widget({ id: "t", title: "Over time", group: "company", measure: "financed_emissions", chart: "line", width: 6 }),
    widget({ id: "f3", title: "By company", group: "company", measure: "financed_emissions", chart: "treemap", show: "table", width: 6 }),
  ],
  exclusions: [
    widget({ id: "x1", title: "Sector weights before and after", group: "sector", measure: "weight", chart: "ranking", width: 6 }),
    widget({ id: "x2", title: "Excluded companies", group: "company", measure: "weight", chart: "treemap", show: "table", width: 6 }),
  ],
};
export type WidgetView = keyof typeof VIEW_WIDGETS;
export type ViewWidgets = Record<WidgetView, PortfolioWidget[]>;
const EVERY_VIEW = Object.keys(VIEW_WIDGETS) as WidgetView[];
/** What a widget shows instead beside a second portfolio, until a person changes it. */
const COMPARED: Record<string, Partial<PortfolioWidget>> = {
  e3: { width: 6 },
  e4: { title: "Weight of the companies with the lowest ESG scores", measure: "weight", width: 6 },
  f1: { measure: "per_eur_m" },
  f3: { title: "Which companies make the difference", chart: "diverging" },
};
/** The titles of all these widgets: a person has not written them. */
export const OUR_TITLES = [...READY_MADE.flatMap((d) => d.widgets), ...Object.values(VIEW_WIDGETS).flat()].map((w) => w.title);

const alone = (id: string) => Object.values(VIEW_WIDGETS).flat().find((w) => w.id === id)!;
/** The widget with every setting of `from` replaced by the one of `to`; settings that a person has changed stay. */
const exchanged = (w: PortfolioWidget, from: Partial<PortfolioWidget>, to: Partial<PortfolioWidget>): PortfolioWidget => {
  const settings = Object.keys(COMPARED[w.id] ?? {}) as (keyof PortfolioWidget)[];
  return { ...w, ...Object.fromEntries(settings.filter((key) => w[key] === from[key]).map((key) => [key, to[key]])) };
};
const asCompared = (w: PortfolioWidget) => exchanged(w, alone(w.id), COMPARED[w.id]);
const asAlone = (w: PortfolioWidget) => exchanged(w, COMPARED[w.id], alone(w.id));

const orderKey = (view: WidgetView) => `arp.portfolios.order.${view}`;

function inStoredOrder(view: WidgetView): PortfolioWidget[] {
  let stored: string[] = [];
  try {
    stored = (localStorage.getItem(orderKey(view)) ?? "").split(",");
  } catch {
    /* storage blocked: the usual order */
  }
  const place = (w: PortfolioWidget) => (stored.includes(w.id) ? stored.indexOf(w.id) : stored.length);
  return [...VIEW_WIDGETS[view]].sort((a, b) => place(a) - place(b));
}

const eachView = (widgetsOf: (view: WidgetView) => PortfolioWidget[]) => Object.fromEntries(EVERY_VIEW.map((view) => [view, widgetsOf(view)])) as ViewWidgets;

/** The widgets of every such view, as they are shown alone or beside a second portfolio. */
export function useViewWidgets(compared: boolean) {
  const [stored, setStored] = useState(() => eachView(inStoredOrder));
  const change = (view: WidgetView, next: PortfolioWidget[]) => {
    setStored({ ...stored, [view]: compared ? next.map(asAlone) : next });
    try {
      localStorage.setItem(orderKey(view), next.map((w) => w.id).join(","));
    } catch {
      /* storage blocked: the order lasts until the page is left */
    }
  };
  return [useMemo(() => (compared ? eachView((view) => stored[view].map(asCompared)) : stored), [stored, compared]), change] as const;
}
