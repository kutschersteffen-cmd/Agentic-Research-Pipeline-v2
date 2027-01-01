import { Count } from "../../../components/Count";
import { HiddenRows } from "../../../components/ui/HiddenRows";
import { RowsLoading } from "../../../components/ui/RowsLoading";
import { useState } from "react";
import { useSearchInAddress } from "../../../lib/useAddressSearch";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { EmptyCard } from "../../../components/EmptyCard";
import { Icon } from "../../../components/Icon";
import { PageBar } from "../../../components/PageBar";
import { CompanyCell } from "../../../components/ui/CompanyLogo";
import { SortHead, sortedAs } from "../../../components/ui/SortHead";
import { FilterButton } from "../../../components/workbench/FilterButton";
import { companyListPage, heldIssuers } from "./api";
import { NACE_SECTIONS, filterRows, fromIssuer, fromList, sortRows, type CompanyRow, type Scope, type Sort } from "./companyRows";
import { ledgerHref, pctText, storedText, valueText } from "./ledgerFormat";
import { useCompanyGroups, useGroupRows } from "./useCompanyGroups";
import { filled } from "../../../lib/columns";
import { useDebounced } from "../../../lib/useDebounced";
import { useNearEnd } from "../../../lib/useNearEnd";
import { LoadError } from "../../../components/LoadError";

const SEARCH_DELAY_MS = 300;
const SORTED = [["name", "Company"], ["sector", "Sector"], ["country", "Country"]] as const;
const EMPTY = { coverage: "No companies in your coverage yet.", held: "No portfolio holds a company yet." };

/** `#/companies` (spec research-workbench, slice 3): one table of companies, scoped to My coverage, Held or All companies, with search and
 * one Filter button. All companies reads the server a page at a time as the table is scrolled; the other scopes are loaded whole. */
export function CompaniesPage() {
  const [params, setParams] = useSearchParams();
  const groups = useCompanyGroups();
  const held = useQuery({ queryKey: ["portfolio-monitor", "held"], queryFn: heldIssuers, staleTime: 60_000 });
  const heldRows = (held.data?.issuers ?? []).map(fromIssuer);
  const coverage = useGroupRows(groups.coverage);
  const groupId = params.get("group");
  const saved = groupId ? groups.saved.find((g) => g.group_id === groupId) ?? null : null;
  const inGroup = useGroupRows(saved);

  const asked = params.get("scope");
  const [typed, setTyped] = useSearchInAddress();
  const [nace, setNace] = useState<string | null>(null);
  const [country, setCountry] = useState<string | null>(null);
  const q = useDebounced(typed.trim(), SEARCH_DELAY_MS);

  const coverageCount = groups.coverage?.members?.length ?? 0;
  const scope: Scope = asked === "coverage" || asked === "held" || asked === "all" ? asked : coverageCount > 0 ? "coverage" : "all";
  const shown = saved ? null : scope; // a saved group is a scope of its own: no radio is on

  const by = SORTED.find(([id]) => id === params.get("sort"))?.[0];
  const sort: Sort = by ? { by, desc: params.get("desc") === "true" } : null;
  /** A to Z, then Z to A, then the order by revenue again. */
  const press = (id: (typeof SORTED)[number][0]) => setParams((p) => {
    const next = new URLSearchParams(p);
    next.delete("desc");
    if (by !== id) next.set("sort", id);
    else if (sort?.desc) next.delete("sort");
    else next.set("desc", "true");
    return next;
  }, { replace: true });

  const list = useInfiniteQuery({
    queryKey: ["company-list", { q, country, nace, sort }],
    queryFn: ({ pageParam }) => companyListPage({ q, country, nace, sort }, pageParam),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.rows.length, 0);
      return loaded < last.total && last.rows.length > 0 ? loaded : undefined;
    },
    enabled: shown === "all" && (!!asked || groups.settled), // the default scope waits for the groups: My coverage may be it
    placeholderData: keepPreviousData,
  });
  const total = list.data?.pages[0]?.total;
  const onServer = shown === "all";
  const loadedRows = onServer ? (list.data?.pages ?? []).flatMap((p) => p.rows.map(fromList)) : null;
  const pool: CompanyRow[] = saved ? inGroup.rows : scope === "held" ? heldRows : coverage.rows;
  const loading = onServer ? list.isPending : saved ? inGroup.pending : scope === "held" ? held.isPending : !groups.settled || coverage.pending;
  const rows = loadedRows ?? sortRows(filterRows(pool, { q: typed, country, nace }), sort);
  const found = onServer ? total : loading ? undefined : rows.length;
  const countries = onServer ? list.data?.pages[list.data.pages.length - 1]?.countries ?? [] : [...new Set(pool.flatMap((r) => (r.country ? [r.country] : [])))].sort();
  const end = useNearEnd(() => void list.fetchNextPage(), onServer && list.hasNextPage && !list.isFetchingNextPage);

  const pick = (s: Scope) => setParams((p) => { const next = new URLSearchParams(p); next.set("scope", s); next.delete("group"); return next; });
  const radios: [Scope, string, number | null | undefined][] = [
    ["coverage", "My coverage", groups.loaded ? coverageCount : null],
    ["held", "Held", held.data ? heldRows.length : null],
    ["all", "All companies", total],
  ];
  // Figures nobody has stand in no column. Company, sector and country have fixed widths, so a figure that arrives with a later page moves nothing.
  const has = filled(rows, { ticker: (r) => r.ticker, revenue: (r) => r.revenue, capex: (r) => r.capexPct, rnd: (r) => r.rndPct });
  const error = onServer ? list.error : shown === "held" ? held.error : groups.error;

  return (
    <div className="page wb-page">
      <header>
        <PageBar title="Companies" />
        <div className="wb-toolbar">
          <fieldset className="seg co-scope">
            <legend className="visually-hidden">Scope</legend>
            {radios.map(([id, label, n]) => (
              <label key={id}>
                <input type="radio" name="scope" checked={shown === id} onChange={() => pick(id)} />
                {label}<Count n={n} />
              </label>
            ))}
          </fieldset>
          <span className="wb-find">
            <Icon name="Search" />
            <input className="wb-search" type="search" aria-label="Search companies" placeholder="Name, ticker or ISIN" aria-busy={list.isPlaceholderData} value={typed} onChange={(e) => setTyped(e.target.value)} />
            {found != null && (typed || found !== radios.find(([id]) => id === shown)?.[2]) && <span>{found.toLocaleString("en-US")}<i> {found === 1 ? "company" : "companies"}</i></span>}
          </span>
          <FilterButton groups={[
            { name: "Sector", options: NACE_SECTIONS, value: nace, onChange: setNace },
            { name: "Country", options: countries.map((c) => ({ value: c, label: c })), value: country, onChange: setCountry },
          ]} />
        </div>
      </header>
      {saved && <p className="muted">{saved.name}</p>}
      {error && <LoadError what={onServer || shown === "held" ? "The companies" : "The company groups"} error={error} />}
      {!error && !loading && rows.length === 0 && (
        scope === "all" && !saved && !typed && !q && !nace && !country && !list.isPlaceholderData
          ? <EmptyCard title="No companies loaded yet" text="They come in with the files you load in Feeds."><a className="button-link btn-primary" href="#/feeds"><Icon name="Upload" />Open Feeds</a></EmptyCard>
          : <p className="muted">{typed || nace || country || saved || scope === "all" ? "No company matches." : EMPTY[scope]}</p>
      )}
      {/* above the table, which keeps its height: under it a phone has the bar of the app */}
      {!onServer && <HiddenRows hidden={pool.length - rows.length} unit={["company is", "companies are"]} onShowAll={() => { setTyped(""); setNace(null); setCountry(null); }} />}
      {rows.length > 0 && (
        <div className="scroll-box scroll-page">
          <table className="co-table co-list">
            <caption className="visually-hidden">Companies</caption>
            <thead>
              <tr>
                {SORTED.map(([id, name]) => <SortHead key={id} name={name} sorted={sortedAs(by === id, sort?.desc)} onSort={() => press(id)} />)}
                {has.has("ticker") && <th scope="col">Ticker</th>}{has.has("revenue") && <th scope="col" className="r">Revenue</th>}{has.has("capex") && <th scope="col" className="r">Capex %</th>}{has.has("rnd") && <th scope="col" className="r">R&amp;D %</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) window.location.hash = ledgerHref(r.id).slice(1); }}>
                  <td><CompanyCell company={r.id} name={r.name}><a href={ledgerHref(r.id)}>{r.name}</a></CompanyCell></td>
                  <td>{r.sector ?? "—"}</td>
                  <td>{r.country ?? "—"}</td>
                  {has.has("ticker") && <td className="mono">{r.ticker ?? "—"}</td>}
                  {/* always billions: rows load as the list scrolls, and a column that mixes m and bn is easily misread */}
                  {has.has("revenue") && <td className="mono r" title={r.revenue ? storedText(r.revenue.value, r.revenue.unit) : undefined}>{r.revenue ? valueText(r.revenue.value, r.revenue.unit, true) : "—"}</td>}
                  {has.has("capex") && <td className="mono r">{r.capexPct != null ? pctText(r.capexPct) : "—"}</td>}
                  {has.has("rnd") && <td className="mono r">{r.rndPct != null ? pctText(r.rndPct) : "—"}</td>}
                </tr>
              ))}
            </tbody>
          </table>
          <div ref={end} aria-hidden="true" />
        </div>
      )}
      {onServer && list.isFetchingNextPage && <p className="muted loading" role="status">Loading more…</p>}
      {loading && !error && <RowsLoading rows={10} what="Loading…" compact />}
    </div>
  );
}
