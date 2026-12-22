import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { FilterButton } from "../../../components/workbench/FilterButton";
import { companyListPage, heldIssuers } from "./api";
import { NACE_SECTIONS, filterRows, fromIssuer, fromList, type CompanyRow, type Scope } from "./companyRows";
import { ledgerHref, pctText, storedText, valueText } from "./ledgerFormat";
import { useCompanyGroups, useGroupRows } from "./useCompanyGroups";

const SEARCH_DELAY_MS = 300;
const EMPTY: Record<Scope, string> = { coverage: "No companies in your coverage yet.", held: "No portfolio holds a company yet.", all: "No company matches." };

/** `value`, but only once it has stayed the same for `ms`. */
function useDebounced<T>(value: T, ms: number): T {
  const [late, setLate] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setLate(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return late;
}

/** Calls `onNear` when the element is on screen (or just below it) and `enabled`. */
function useNearEnd(onNear: () => void, enabled: boolean) {
  const end = useRef<HTMLDivElement>(null);
  const latest = useRef(onNear);
  latest.current = onNear;
  useEffect(() => {
    const el = end.current;
    if (!enabled || !el || typeof IntersectionObserver === "undefined") return;
    const box = el.closest(".scroll-box");
    const root = box && box.scrollHeight > box.clientHeight ? box : null; // on a phone the page scrolls, not the table
    const watch = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && latest.current(), { root, rootMargin: "200px" });
    watch.observe(el);
    return () => watch.disconnect();
  }, [enabled]);
  return end;
}

/** `#/companies` (spec research-workbench, slice 3): one table of companies, scoped to My coverage, Held or All companies, with search and
 * one Filter button. All companies reads the server a page at a time as the table is scrolled; the other scopes are loaded whole. */
export function CompaniesPage() {
  const [params, setParams] = useSearchParams();
  const groups = useCompanyGroups();
  const held = useQuery({ queryKey: ["portfolio-monitor", "held"], queryFn: heldIssuers, staleTime: 60_000 });
  const heldRows = (held.data?.issuers ?? []).map(fromIssuer);
  const coverageRows = useGroupRows(groups.coverage);
  const groupId = params.get("group");
  const saved = groupId ? groups.saved.find((g) => g.group_id === groupId) ?? null : null;
  const savedRows = useGroupRows(saved);

  const asked = params.get("scope");
  const [typed, setTyped] = useState("");
  const [nace, setNace] = useState<string | null>(null);
  const [country, setCountry] = useState<string | null>(null);
  const q = useDebounced(typed.trim(), SEARCH_DELAY_MS);

  const coverageCount = groups.coverage?.members?.length ?? 0;
  const scope: Scope = asked === "coverage" || asked === "held" || asked === "all" ? asked : coverageCount > 0 ? "coverage" : "all";
  const shown = saved ? null : scope; // a saved group is a scope of its own: no radio is on

  const list = useInfiniteQuery({
    queryKey: ["company-list", { q, country, nace }],
    queryFn: ({ pageParam }) => companyListPage({ q, country, nace }, pageParam),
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
  const pool: CompanyRow[] = saved ? savedRows : scope === "held" ? heldRows : coverageRows;
  const rows = loadedRows ?? filterRows(pool, { q: typed, country, nace });
  const countries = onServer ? list.data?.pages[list.data.pages.length - 1]?.countries ?? [] : [...new Set(pool.flatMap((r) => (r.country ? [r.country] : [])))].sort();
  const end = useNearEnd(() => void list.fetchNextPage(), onServer && list.hasNextPage && !list.isFetchingNextPage);

  const pick = (s: Scope) => setParams((p) => { const next = new URLSearchParams(p); next.set("scope", s); next.delete("group"); return next; });
  const radios: [Scope, string][] = [
    ["coverage", `My coverage · ${coverageCount}`],
    ["held", `Held${held.data ? ` · ${heldRows.length}` : ""}`],
    ["all", `All companies${total != null ? ` · ${total}` : ""}`],
  ];
  const error = onServer ? list.error : shown === "held" ? held.error : null;

  return (
    <div className="page wb-page">
      <header>
        <div className="page-bar"><h1>Companies</h1></div>
        <div className="wb-toolbar">
          <fieldset className="co-scope">
            <legend className="visually-hidden">Scope</legend>
            {radios.map(([id, label]) => (
              <label key={id}>
                <input type="radio" name="scope" checked={shown === id} onChange={() => pick(id)} />
                {label}
              </label>
            ))}
          </fieldset>
          <input className="wb-search" type="search" aria-label="Search companies" placeholder="Name, ticker or ISIN" value={typed} onChange={(e) => setTyped(e.target.value)} />
          <FilterButton groups={[
            { name: "Sector", options: NACE_SECTIONS, value: nace, onChange: setNace },
            { name: "Country", options: countries.map((c) => ({ value: c, label: c })), value: country, onChange: setCountry },
          ]} />
        </div>
      </header>
      {saved && <p className="muted">{saved.name}</p>}
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {!error && rows.length === 0 && (onServer ? list.isSuccess : true) && <p className="muted">{typed || nace || country ? "No company matches." : EMPTY[shown ?? "all"]}</p>}
      {rows.length > 0 && (
        <div className="scroll-box scroll-page">
          <table className="co-table">
            <caption className="visually-hidden">Companies</caption>
            <thead>
              <tr><th scope="col">Company</th><th scope="col">Ticker</th><th scope="col">Sector</th><th scope="col">Country</th><th scope="col">Revenue</th><th scope="col">Capex %</th><th scope="col">R&amp;D %</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) window.location.hash = ledgerHref(r.id).slice(1); }}>
                  <td><a href={ledgerHref(r.id)}>{r.name}</a></td>
                  <td className="mono">{r.ticker ?? "—"}</td>
                  <td>{r.sector ?? "—"}</td>
                  <td>{r.country ?? "—"}</td>
                  {/* always billions: rows load as the list scrolls, and a column that mixes m and bn is easily misread */}
                  <td className="mono" title={r.revenue ? storedText(r.revenue.value, r.revenue.unit) : undefined}>{r.revenue ? valueText(r.revenue.value, r.revenue.unit, true) : "—"}</td>
                  <td className="mono">{r.capexPct != null ? pctText(r.capexPct) : "—"}</td>
                  <td className="mono">{r.rndPct != null ? pctText(r.rndPct) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div ref={end} aria-hidden="true" />
        </div>
      )}
      {onServer && list.isFetchingNextPage && <p className="muted" role="status">Loading more…</p>}
      {onServer && list.isPending && !error && <p className="muted" role="status">Loading…</p>}
    </div>
  );
}
