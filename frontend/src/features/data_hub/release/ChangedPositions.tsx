import { useState } from "react";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { WorkButton } from "../../../components/WorkButton";
import { useDebounced } from "../../../lib/useDebounced";
import { formatCount } from "../portfolios/format";
import { compareQuery, exportPositions, positionsPage, refusalOf, type HubState, type PositionKind } from "./api";
import { dayText, percent } from "./format";
import { HubPage, NotRead } from "./parts";
import { useShownState } from "./useShownState";
import { datesBefore } from "./StateComparison";
import { Icon } from "../../../components/Icon";

const KINDS: Record<PositionKind, string> = { new: "New", sold: "Sold", changed: "Changed" };
const SEARCH_DELAY_MS = 250;

/** `#/release/positions?state=<id>`: positions that are new, sold, or changed by more than 0.1 points. */
export function ChangedPositions({ stateId }: { stateId: string | null }) {
  const { state, read } = useShownState(stateId);
  const back = state?.released_at ? `#/release/states/${encodeURIComponent(state.state_id)}` : "#/release";
  return (
    <HubPage title="Changes by position">
      <p className="page-what"><a href={back}>{state?.released_at ? `Back to ${state.name}` : "Back to Release"}</a></p>
      {state ? <Positions state={state} /> : read.data !== undefined ? <p className="muted">There is no new state.</p> : <NotRead read={read} failed="The positions could not be loaded. The data in use has not changed." />}
    </HubPage>
  );
}

function Positions({ state }: { state: HubState }) {
  const id = state.state_id;
  const [portfolio, setPortfolio] = useState("");
  const [kind, setKind] = useState<PositionKind | "">("");
  const [typed, setTyped] = useState("");
  const [failedExport, setFailedExport] = useState<unknown>(null);
  const q = useDebounced(typed.trim(), SEARCH_DELAY_MS);
  const filter = { portfolio: portfolio || undefined, kind: kind || undefined, q: q || undefined };
  const comparison = useQuery(compareQuery(id)).data;
  const list = useInfiniteQuery({
    queryKey: ["data-hub", "states", id, "positions", filter],
    queryFn: ({ pageParam }) => positionsPage(id, filter, pageParam),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((sum, page) => sum + page.rows.length, 0);
      return last.rows.length > 0 && loaded < last.total ? loaded : undefined;
    },
    placeholderData: keepPreviousData,
  });
  const rows = list.data?.pages.flatMap((page) => page.rows) ?? [];
  const total = list.data?.pages[0].total ?? 0;
  const [before, ...otherDates] = comparison ? datesBefore(comparison) : [];
  return (
    <>
      <div className="pf-filters">
        <label className="pf-field pf-wide">Search<input type="search" placeholder="Company" value={typed} onChange={(e) => setTyped(e.target.value)} /></label>
        <label className="pf-field pf-wide">Portfolio
          <select value={portfolio} onChange={(e) => setPortfolio(e.target.value)}>
            <option value="">All portfolios</option>
            {comparison?.portfolios.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label className="pf-field">Change
          <select value={kind} onChange={(e) => setKind(e.target.value as PositionKind | "")}>
            <option value="">All</option>
            {Object.entries(KINDS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <span className="pf-end wg-actions">
          <WorkButton disabled={total === 0} onClick={() => { setFailedExport(null); return exportPositions(id, filter).catch(setFailedExport); }}><Icon name="Download" />Export</WorkButton>
        </span>
      </div>
      {failedExport != null && <p className="error-text" role="alert">{`The file was not exported. ${refusalOf(failedExport)}`}</p>}
      {!list.data || list.isError ? <NotRead read={list} failed="The positions could not be loaded. The data in use has not changed." /> : (
        <>
          <p className="muted" role="status">{total === 0 ? "No position matches." : `${formatCount(rows.length)} of ${formatCount(total)} positions`}</p>
          {total > 0 && (
            <div className="table-wrap scroll-page dr-positions" aria-busy={list.isPlaceholderData}>
              <table className="data-table pf-table pf-figures">
                <thead><tr><th>Company</th><th>Portfolio</th><th className="r">{before && otherDates.length === 0 ? dayText(before) : "Before"}</th><th className="r">{dayText(state.as_of)}</th><th>Change</th></tr></thead>
                <tbody>
                  {rows.map((row, i) => (
                    <tr key={`${row.portfolio}/${row.company}/${i}`}><td>{row.company}</td><td>{row.portfolio}</td><td className="r">{percent(row.before_pct)}</td><td className="r">{percent(row.now_pct)}</td><td>{KINDS[row.kind]}</td></tr>
                  ))}
                </tbody>
              </table>
              {list.hasNextPage && <button type="button" className="dr-more" disabled={list.isFetchingNextPage} aria-busy={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>Show more</button>}
            </div>
          )}
        </>
      )}
    </>
  );
}
