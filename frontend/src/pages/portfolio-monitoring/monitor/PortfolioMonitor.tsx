import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import { useWindowedRows } from "../../../lib/useWindowedRows";
import { ChartSpecView } from "./ChartSpecView";
import {
  formatEur,
  formatEmissions,
  formatNum,
  formatPct,
  nextSort,
  searchIssuers,
  sortIssuers,
  type MonitorResponse,
  type Sort,
  type SortKey,
} from "./format";

type Filters = { asset_class: string; sector: string; region: string; hotspots_only: boolean };

const NO_FILTERS: Filters = { asset_class: "", sector: "", region: "", hotspots_only: false };

/** Height of every issuer row and of the header row, in px: the table draws only the rows in view. */
const ROW_HEIGHT = 40;
const LEDGER_COLUMNS = 10;

const SORTABLE: [SortKey, string][] = [
  ["exposure_eur", "Exposure"],
  ["financed_emissions_ktco2e", "Financed emissions"],
  ["waci_tco2e_per_eur_m", "WACI"],
  ["composite_risk_score", "Composite"],
  ["walk_talk_gap", "Walk-talk gap"],
];

function loadMonitor(f: Filters, portfolioId: string): Promise<MonitorResponse> {
  const query = {
    portfolio_id: portfolioId || undefined,
    asset_class: f.asset_class || undefined,
    sector: f.sector || undefined,
    region: f.region || undefined,
    hotspots_only: f.hotspots_only || undefined,
  };
  return typedApi.GET("/api/portfolio/monitor", { params: { query } }).then((r) => unwrap(r));
}

/** The Financed emissions tab of Portfolio analytics (spec design-studio-redesign slice 4): EUR exposure, financed
 * emissions, hotspots and programme gaps. `portfolioId` is the pane's single selected portfolio, "" for all.
 * Every number comes from GET /api/portfolio/monitor. */
export function PortfolioMonitor({ portfolioId = "" }: { portfolioId?: string }) {
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [sort, setSort] = useState<Sort>({ key: "exposure_eur", dir: "desc" });
  const [search, setSearch] = useState("");
  const [question, setQuestion] = useState("");

  const all = useQuery({ queryKey: ["portfolio-monitor", NO_FILTERS, ""], queryFn: () => loadMonitor(NO_FILTERS, "") });
  const monitor = useQuery({ queryKey: ["portfolio-monitor", filters, portfolioId], queryFn: () => loadMonitor(filters, portfolioId), placeholderData: keepPreviousData });
  const ask = useMutation({
    mutationFn: (q: string) =>
      typedApi
        .POST("/api/portfolio/ask", { body: { question: q, portfolio_ids: portfolioId ? [portfolioId] : [] } })
        .then((r) => unwrap(r)),
  });

  const data = monitor.data;
  const ledger = useMemo(() => (data ? sortIssuers(searchIssuers(data.issuers, search), sort) : []), [data, search, sort]);
  const rows = useWindowedRows(ledger.length, ROW_HEIGHT);
  const { scrollToTop } = rows;
  // A new filter, search, sort or portfolio starts the issuer table at its top.
  useEffect(scrollToTop, [scrollToTop, filters, search, sort, portfolioId]);
  const set = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }));
  const options = all.data;

  return (
    <div className="page pm-page">
      <h2>Financed emissions</h2>
      <p className="muted">Exposure, financed emissions and engagement coverage across the latest holdings snapshots. All figures in EUR.</p>

      <div className="toolbar pm-filters">
        <label>
          Asset class
          <select value={filters.asset_class} onChange={(e) => set({ asset_class: e.target.value })}>
            <option value="">All</option>
            <option value="equity">Equity</option>
            <option value="fixed_income">Fixed income</option>
          </select>
        </label>
        <label>
          Sector
          <select value={filters.sector} onChange={(e) => set({ sector: e.target.value })}>
            <option value="">All</option>
            {options?.by_sector.map((s) => <option key={s.label} value={s.label}>{s.label}</option>)}
          </select>
        </label>
        <label>
          Region
          <select value={filters.region} onChange={(e) => set({ region: e.target.value })}>
            <option value="">All</option>
            {options?.by_region.map((s) => <option key={s.label} value={s.label}>{s.label}</option>)}
          </select>
        </label>
        <label className="pm-check">
          <input type="checkbox" checked={filters.hotspots_only} onChange={(e) => set({ hotspots_only: e.target.checked })} />
          Hotspots only
        </label>
      </div>

      {monitor.error && <p className="error-text" role="alert">{detailOf(monitor.error)}</p>}
      {!data && !monitor.error && <p className="muted" role="status">Loading…</p>}

      {data && (
        <>
          <div className="pm-kpis">
            <Tile label="Exposure" value={formatEur(data.kpis.exposure_eur)} />
            <Tile label="Financed emissions" value={data.kpis.financed_emissions_ktco2e === null ? "–" : `${formatNum(data.kpis.financed_emissions_ktco2e)} ktCO2e`} note={data.kpis.simulated ? "Simulated" : undefined} />
            <Tile
              label="WACI"
              value={data.kpis.waci_tco2e_per_eur_m === null || data.kpis.waci_tco2e_per_eur_m === undefined ? "–" : `${formatNum(data.kpis.waci_tco2e_per_eur_m)} tCO2e/EUR m`}
              note={`Coverage ${formatPct(data.kpis.waci_coverage_pct)}${data.kpis.simulated ? " · Simulated" : ""}`}
            />
            <Tile label="Issuers" value={String(data.kpis.issuer_count)} />
            <Tile label="Hotspots" value={String(data.kpis.hotspot_count)} />
            <Tile label="Engaged exposure" value={formatPct(data.kpis.engaged_exposure_pct)} />
          </div>

          {data.issuers.length === 0 ? (
            <p className="card muted" role="status">
              {options && options.issuers.length > 0 ? "No issuers match these filters." : "No registry-linked holdings yet."}
            </p>
          ) : (
            <>
              <div className="pm-charts">
                {data.charts.map((c) => <ChartSpecView key={c.chart_id} spec={c} />)}
              </div>

              <h3>Programme gaps</h3>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr><th>Programme</th><th>Assessed</th><th>Flagged</th><th>Avg gap</th></tr>
                  </thead>
                  <tbody>
                    {data.programme_gaps.map((g) => (
                      <tr key={g.programme_id}>
                        <td>{g.label}</td>
                        <td>{g.assessed_issuers}</td>
                        <td>{g.flagged_issuers}</td>
                        <td>{formatNum(g.avg_gap_score)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <h3>Issuers</h3>
              <input
                type="search"
                className="pm-search"
                aria-label="Search issuers"
                placeholder="Search issuers"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <div
                className="table-wrap pm-ledger"
                ref={rows.boxRef}
                role="region"
                aria-label="Issuers table"
                tabIndex={0}
                style={{ "--pm-row-h": `${ROW_HEIGHT}px` } as CSSProperties}
              >
                <table className="data-table" aria-rowcount={ledger.length + 1}>
                  <thead>
                    <tr aria-rowindex={1}>
                      <th>Issuer</th>
                      <th>Sector</th>
                      <th>Region</th>
                      {SORTABLE.map(([key, label]) => (
                        <th key={key} aria-sort={sort.key === key ? (sort.dir === "desc" ? "descending" : "ascending") : undefined}>
                          <button type="button" className="link-button" onClick={() => setSort((s) => nextSort(s, key))}>
                            {label}
                            {sort.key === key ? (sort.dir === "desc" ? " ↓" : " ↑") : ""}
                          </button>
                        </th>
                      ))}
                      <th>Share</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="pm-spacer" aria-hidden="true" style={{ height: rows.before }}><td colSpan={LEDGER_COLUMNS} /></tr>
                    {ledger.slice(rows.start, rows.end).map((i, n) => (
                      <tr key={i.company_id} aria-rowindex={rows.start + n + 2}>
                        <td><a href={`#/companies/${encodeURIComponent(i.company_id)}`} title={i.issuer_name}>{i.issuer_name}</a></td>
                        <td>{i.sector}</td>
                        <td>{i.region}</td>
                        <td>{formatEur(i.exposure_eur)}</td>
                        <td>{formatEmissions(i.financed_emissions_ktco2e)}{i.simulated && " · Simulated"}</td>
                        <td>{formatNum(i.waci_tco2e_per_eur_m)}</td>
                        <td>{formatNum(i.composite_risk_score)}</td>
                        <td>{formatNum(i.walk_talk_gap)}</td>
                        <td>{shareOf(i.financed_emissions_ktco2e, data.kpis.financed_emissions_ktco2e)}</td>
                        <td>
                          <span className="pm-status">
                            {i.is_hotspot && <span className="badge badge-low">Hotspot</span>}
                            {i.active_engagement_id && <span className="badge badge-high">Engaged</span>}
                          </span>
                        </td>
                      </tr>
                    ))}
                    <tr className="pm-spacer" aria-hidden="true" style={{ height: rows.after }}><td colSpan={LEDGER_COLUMNS} /></tr>
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}

      <section className="card pm-ask">
        <h3>Ask the portfolio</h3>
        <form
          data-box="chat"
          onSubmit={(e) => {
            e.preventDefault();
            if (question.trim()) ask.mutate(question.trim());
          }}
        >
          <input aria-label="Question" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="e.g. What is our exposure by sector?" />
          <button type="submit" disabled={ask.isPending || !question.trim()}>{ask.isPending ? "Asking…" : "Ask"}</button>
        </form>
        {ask.error && <p className="error-text" role="alert">{detailOf(ask.error)}</p>}
        {ask.data && (
          <>
            <p>{ask.data.answer_text || ask.data.clarification_needed}</p>
            {ask.data.chart_spec && <ChartSpecView spec={ask.data.chart_spec} />}
          </>
        )}
      </section>
    </div>
  );
}

/** An issuer's share of all financed emissions in view; `–` when it or the total is unknown or 0. */
function shareOf(part: number | null, total: number | null): string {
  return part === null || !total ? "–" : formatPct((part * 100) / total);
}

/** The response's `detail`, without the `<status>: ` prefix `unwrap` adds. */
function detailOf(error: unknown): string {
  return (error as Error).message.replace(/^\d{3}: /, "");
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="metric-tile">
      <span className="metric-tile-label">{label}</span>
      <span className="metric-tile-value">{value}</span>
      {note && <span className="metric-tile-source">{note}</span>}
    </div>
  );
}
