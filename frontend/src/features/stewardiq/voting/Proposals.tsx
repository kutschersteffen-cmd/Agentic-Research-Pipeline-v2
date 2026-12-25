import { useEffect, useState } from "react";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { apiMessage } from "../../../lib/apiError";
import { votingApi, votingKeys, type Line, type LineSort } from "./api";
import { totals, type Selected, type Votes } from "./cube";
import { DataTable, VoteDot, type Column } from "./DataTable";
import type { Change } from "./FilterBar";
import { FilterSelects } from "./FiltersPanel";
import type { Filters } from "./filters";
import type { Widget } from "./layouts";
import { categoriesText, count, dayText, percent, type NameOf } from "./names";
import type { Look } from "./look";
import { sortedAs } from "../../../components/ui/SortHead";
import { useDetails, useInFile } from "./openDetails";

/** The page `Proposals`: its filters below the bar, and the list of items. */

const SELECTS = ["category", "pillar", "proponent", "country", "sector", "meeting_type", "vote", "guideline"] as const;

export function ProposalFilters({ votes, filters, names, onChange }: { votes: Votes; filters: Filters; names: NameOf; onChange: Change }) {
  return (
    <div className="va-selects">
      <FilterSelects keys={SELECTS} votes={votes} filters={filters} names={names} onChange={onChange} />
      <SearchField text={filters.q ?? ""} onSearch={(q) => onChange({ ...filters, q: q || undefined })} />
    </div>
  );
}

const TYPING_MS = 400;
function SearchField({ text, onSearch }: { text: string; onSearch: (text: string) => void }) {
  const [typed, setTyped] = useState(text);
  const [shown, setShown] = useState(text);
  if (text !== shown) { setShown(text); if (text !== typed.trim()) setTyped(text); } // the filter was cleared or came with a link
  useEffect(() => {
    const wanted = typed.trim();
    if (wanted === text) return;
    const timer = setTimeout(() => onSearch(wanted), TYPING_MS);
    return () => clearTimeout(timer);
  });
  return (
    <label className="va-field va-find">Search company, item or reason
      <input type="search" value={typed} placeholder="For example climate or auditor" onChange={(e) => setTyped(e.target.value)} />
      <small>Filters the list only, not the charts and key figures.</small>
    </label>
  );
}

export const SEARCHING = "Searching the proposals…";
/** `2,410 proposals, 512 voted against management (21.2%)`. Words are searched by the server, everything else is counted here. */
export function useProposalHeading(filters: Filters, selected: Selected, enabled: boolean): string {
  const searched = enabled && Boolean(filters.q);
  const totalOf = (asked: Filters) => ({
    queryKey: votingKeys.lines(asked, { limit: 1 }), queryFn: () => votingApi.lines(asked, { limit: 1 }), enabled: searched, placeholderData: keepPreviousData, select: (r: { total: number }) => r.total,
  });
  const found = useQuery(totalOf(filters)).data;
  const refused = useQuery(totalOf({ ...filters, against_only: true })).data;
  if (!enabled) return "";
  const counted = searched ? null : totals(selected);
  const items = counted?.items ?? found;
  const against = counted?.against ?? refused;
  if (items === undefined || against === undefined) return SEARCHING;
  return `${count(items)} ${items === 1 ? "proposal" : "proposals"}, ${count(against)} voted against management${items ? ` (${percent((100 * against) / items)})` : ""}`;
}

const COLUMNS: (Column & { by?: LineSort })[] = [
  { name: "Date", width: 9, by: "date" }, { name: "Company", long: true, width: 14, by: "company" }, { name: "Item", long: true, width: 22, by: "item" }, { name: "Category", long: true, width: 13, by: "category" },
  { name: "E, S or G", width: 8, extra: true }, { name: "Proposed by", width: 9, extra: true }, { name: "Market", long: true, width: 8 }, { name: "Vote", width: 8, by: "vote" }, { name: "Against mgmt.", width: 9, extra: true },
];

/** Every item of the selection, sorted by the server. A click on a row opens its details. */
export function Proposals({ widget, filters, names, sort, onSort }: { widget: Widget; filters: Filters; names: NameOf; sort: Look["sort"]; onSort: (sort: Look["sort"]) => void }) {
  const open = useDetails();
  const page = useInFile() ? 500 : 200;
  const lines = useInfiniteQuery({
    queryKey: [...votingKeys.lines(filters, { limit: page, ...sort }), "pages"],
    queryFn: ({ pageParam }) => votingApi.lines(filters, { limit: page, offset: pageParam, ...sort }),
    initialPageParam: 0, getNextPageParam: (last, pages) => (pages.length * page < last.total ? pages.length * page : undefined), placeholderData: keepPreviousData,
  });
  if (lines.isError) return <p className="error-text" role="alert">{apiMessage(lines.error)}</p>;
  if (!lines.data) return <p className="wg-note va-lines-wait loading" role="status">Loading proposals…</p>;
  const items = lines.data.pages.flatMap((p) => p.items);
  if (!items.length) return <p className="wg-note va-lines-wait">No proposal fits these filters. Remove one of them above.</p>;
  const columns = COLUMNS.map(({ by, ...column }): Column => (by ? {
    ...column, sorted: sortedAs(sort.sort === by, sort.desc),
    onSort: () => onSort({ sort: by, desc: sort.sort === by ? !sort.desc : by === "date" }), // a new column starts with A, the date with the newest
  } : column));
  const { total } = lines.data.pages[0];
  return (
    <>
      <DataTable label={widget.title} columns={columns} rows={items.map((line) => ({ key: line.item_id, onOpen: () => open({ kind: "vote", line }), cells: cellsOf(line, names) }))} total={total} />
      <div className="va-under">
        <p className="wg-note" data-screen>{total > items.length ? `${count(items.length)} of ${count(total)} are listed.` : ""} A filled dot is a vote against management.</p>
        {lines.hasNextPage && <button type="button" className="va-link" disabled={lines.isFetchingNextPage} aria-busy={lines.isFetchingNextPage} onClick={() => void lines.fetchNextPage()}>{`List ${count(Math.min(page, total - items.length))} more`}</button>}
      </div>
    </>
  );
}

function cellsOf(line: Line, names: NameOf) {
  return [
    dayText(line), line.company, line.description || line.issue, categoriesText(line, names) || "–",
    names("pillar", line.pillar), line.proponent === "shareholder" ? "Shareholder" : "Management", names("country", line.country),
    <span key="vote"><VoteDot against={line.against_management} />{line.vote ? names("vote", line.vote) : "–"}</span>, line.against_management ? "Yes" : "–",
  ];
}
