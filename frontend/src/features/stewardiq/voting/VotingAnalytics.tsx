import "../../../styles/voting.css";
import { useDeferredValue, useMemo, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { votingApi, votingKeys } from "./api";
import { votesOf } from "./cube";
import { withFilters, type Filters } from "./filters";
import type { Page } from "./layouts";
import { namesOf } from "./names";
import type { OpenPage } from "./openDetails";
import { useChartStyle } from "./useChartStyle";
import { WidgetPage } from "./WidgetPage";

const PAGES: { id: Page; label: string }[] = [
  { id: "overview", label: "Overview" }, { id: "proposals", label: "Proposals" }, { id: "company", label: "Company" }, { id: "benchmark", label: "Benchmark" },
];
/** Links from before the pages. */
const RENAMED: Record<string, Page> = { categories: "overview", dashboards: "overview" };

/** `#/proxybeacon/analytics?view=overview|proposals|company|benchmark` (spec voting-dashboards, amendment of 2026-12-22). The address also
 * holds the layout and the filters, so a reload and a shared link show the same. */
export function VotingAnalytics() {
  const [params, setParams] = useSearchParams();
  const view = params.get("view") ?? "overview";
  const page = RENAMED[view] ?? PAGES.find((p) => p.id === view)?.id ?? "overview";
  const left = useRef<Partial<Record<Page, string>>>({}); // the address each page was left with, so coming back changes nothing
  const go = (next: Page, filters?: Filters) => {
    left.current[page] = params.toString();
    const at = new URLSearchParams(left.current[next] ?? { view: next });
    setParams(filters ? withFilters(at, filters) : at);
    if (filters && next !== page) window.scrollTo(0, 0);
  };
  return (
    <div className="va">
      <div className="seg va-pages" role="group" aria-label="Pages of Voting Analytics">
        {PAGES.map((p) => <button key={p.id} type="button" aria-pressed={p.id === page} onClick={() => p.id !== page && go(p.id)}>{p.label}</button>)}
      </div>
      <Loaded page={page} onOpenPage={go} />
    </div>
  );
}

/** Loads all votes once; after that a change of filter needs no request. */
function Loaded({ page, onOpenPage }: { page: Page; onOpenPage: OpenPage }) {
  const cube = useQuery({ queryKey: votingKeys.cube, queryFn: votingApi.cube, staleTime: 5 * 60_000 });
  const guidelines = useQuery({ queryKey: votingKeys.guidelines, queryFn: votingApi.guidelines, staleTime: Infinity });
  // Deferred: the widgets are drawn in slices, so the app answers clicks while the votes are counted for the first time.
  const loaded = useDeferredValue(cube.data);
  const votes = useMemo(() => loaded && votesOf(loaded), [loaded]);
  const names = useMemo(() => votes && guidelines.data && namesOf(votes, guidelines.data), [votes, guidelines.data]);
  const [style, setStyle] = useChartStyle();
  if (cube.isError || guidelines.isError) {
    return (
      <div className="va-wait" role="alert">
        <p>The votes could not be loaded.</p>
        <button type="button" className="va-button" onClick={() => { void cube.refetch(); void guidelines.refetch(); }}>Try again</button>
      </div>
    );
  }
  if (!votes || !names) return <p className="va-wait loading" role="status">Loading votes…</p>;
  if (!votes.meetings.length) return <p className="wg-note">No voting data is loaded.</p>;
  return <WidgetPage page={page} votes={votes} names={names} style={style} onStyle={setStyle} onOpenPage={onOpenPage} />;
}
