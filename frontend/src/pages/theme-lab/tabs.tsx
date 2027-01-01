import type { ComponentType } from "react";
import type { SendUniverse } from "../../components/SendPanel";
import { searchHref, type TabId, type ThemeRef } from "../theme-builder/address";
import { refOf, type ThemeState } from "../theme-builder/themeApi";
import { ResultTab } from "./ResultTab";
import { ReviewTab } from "./ReviewTab";
import { RunTab } from "./RunTab";
import { SearchTab } from "./SearchTab";
import { ChangesTab } from "./ChangesTab";
import { ClassificationTab } from "./values/ClassificationTab";
import { ValuesTab } from "./values/ValuesTab";
import { DeliveryTab } from "./DeliveryTab";
import { useChangesBadge } from "./reviewApi";

/** What a tab of Search & Results gets. */
export type TabProps = { theme: ThemeState; onSendUniverse: SendUniverse };

export interface TabDef {
  id: TabId;
  label: string;
  /** Whether the tab is in the bar for this theme. A slice that builds a tab sets it and its `Content`. */
  shown: boolean | ((theme: ThemeState) => boolean);
  /** A number on the tab. It may read the server: the bar calls it as a hook inside its own small component. */
  useBadge?: (theme: ThemeState) => number;
  Content: ComponentType<TabProps> | null;
}

const hasFinishedRun = (t: ThemeState) => t.run_status === "completed" || t.run_status === "partially_completed" || t.ratings.state !== "draft";

/** The tabs of Search & Results, in order. */
export const TABS: TabDef[] = [
  { id: "search", label: "Search", shown: true, Content: SearchTab },
  { id: "run", label: "Run", shown: true, Content: RunTab },
  { id: "review", label: "Review", shown: true, useBadge: (theme) => (theme.ratings.points_open ?? 0) + (theme.ratings.values_open ?? 0), Content: ReviewTab },
  { id: "result", label: "Result", shown: true, Content: ResultTab },
  { id: "values", label: "Values", shown: true, Content: ValuesTab },
  { id: "classification", label: "Classification", shown: true, Content: ClassificationTab },
  { id: "changes", label: "Changes", shown: true, useBadge: useChangesBadge, Content: ChangesTab },
  { id: "delivery", label: "Delivery", shown: hasFinishedRun, Content: DeliveryTab },
];

export const isShown = (tab: TabDef, theme: ThemeState): boolean => (typeof tab.shown === "function" ? tab.shown(theme) : tab.shown) && tab.Content !== null;

/** The tab that stands for `wanted`. A tab that is not built yet leads where today's page does: Review to Run while companies are unclear, else to Result; Changes to Search; Delivery to Result. */
export function resolveTab(wanted: TabId, theme: ThemeState): TabId {
  const tab = TABS.find((t) => t.id === wanted);
  if (tab && isShown(tab, theme)) return wanted;
  if (wanted === "review") return theme.ratings.unclear > 0 ? "run" : "result";
  return wanted === "delivery" ? "result" : "search";
}

/** The tab of Search & Results a theme waits on. */
export const waitingTab = (theme: ThemeState): TabId => resolveTab((["run", "review", "changes", "delivery"] as const).find((id) => id === theme.next_step) ?? "search", theme);

/** The address of the page a theme waits on. */
export function nextHref(theme: ThemeState): string {
  const ref: ThemeRef = refOf(theme);
  const page = ["machine", "companies"].includes(theme.next_step) ? theme.next_step : "search";
  return page === "search" ? searchHref(ref, waitingTab(theme)) : `#/rdLab/${page}/${encodeURIComponent(ref.taxonomyId)}/${ref.version}`;
}
