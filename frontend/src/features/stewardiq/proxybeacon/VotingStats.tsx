import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { downloadFile } from "../../../api/client";
import { dateText } from "./votes";
import { Dashboards } from "./Dashboards";
import { VotesReport } from "./VotesReport";
import { dashboardKeys, dashboardsApi, tableWidget } from "./dashboards";
import { StatsTable, n } from "./StatsTable";
import { ADDITIVE, CHARTS, Chart, MEASURES, capOf, type ChartType, type Measure } from "./voteCharts";
import { GROUP_LABELS, PAGE, votingStatsApi, votingStatsKeys, type Filters, type Group, type Stats, type StatsExtra, type StatsRow } from "./votingStats";

const VIEWS = [
  { id: "overview", label: "Overview" },
  { id: "company", label: "Company" },
  { id: "benchmark", label: "Benchmark" },
  { id: "categories", label: "Categories" },
  { id: "dashboards", label: "Dashboards" },
] as const;
const BENCHMARK_GROUPS: { id: Group; label: string }[] = [
  { id: "region", label: "Region" },
  { id: "sector", label: "Sector" },
  { id: "company", label: "Company" },
];
const REGIONS = ["Europe (ex-UK)", "United Kingdom", "North America", "Asia-Pacific (Dev.)", "Emerging Markets", "Unknown"];

/** `keep`: show the last result while a new filter loads, so a block keeps its chart choice. */
function useStats(group: Group, f: Filters, extra: StatsExtra = {}, enabled = true, keep = false) {
  return useQuery({
    queryKey: votingStatsKeys.stats(group, f, extra), queryFn: () => votingStatsApi.stats(group, f, extra), enabled,
    placeholderData: keep ? keepPreviousData : undefined,
  });
}

function Figures({ totals }: { totals: Stats["totals"] }) {
  const figures: [string, string][] = [
    ["Meetings", n(totals.meetings)], ["Items", n(totals.items)], ["Voted", n(totals.voted)],
    ["Against management", n(totals.against_management)], ["Against %", String(totals.against_pct)],
  ];
  return (
    <dl className="pb-kpis" aria-label="Figures">
      {figures.map(([label, value]) => <div key={label}><dt>{value}</dt><dd>{label}</dd></div>)}
    </dl>
  );
}

/** A stats table that can also be drawn as a chart (`Show as`); a block starts as its `initial` view, a table unless given. */
function StatsBlock({ title, group, filters, rows, sort, limit, onPick, initial = "table" }: {
  title: string; group: Group; filters: Filters; rows: StatsRow[]; sort?: "items" | "against_pct"; limit?: number; onPick?: (key: string) => void;
  initial?: "table" | ChartType;
}) {
  const [show, setShow] = useState<"table" | ChartType>(initial);
  const [measure, setMeasure] = useState<Measure>("items");
  const [split, setSplit] = useState<Group | "">("");
  const chart = CHARTS.find((c) => c.id === show);
  const needsSplit = chart !== undefined && "needsSplit" in chart;
  const chosen = split === group ? "" : split;
  const splitBy: Group | undefined = chart && "split" in chart ? chosen || (needsSplit ? (group === "year" ? "category" : "year") : undefined) : undefined;
  const heat = show === "heatmap"; // a heat map draws every group and year, the other charts the largest ones
  const cap = heat ? 40 : 12;
  const thenLimit = heat ? 12 : 6;
  const crossed = useStats(group, filters, { sort, limit: Math.min(limit ?? cap, cap), then_by: splitBy, then_limit: thenLimit }, splitBy !== undefined);
  const measures = chart && "additive" in chart ? MEASURES.filter((m) => ADDITIVE.includes(m.id)) : MEASURES;
  const used = measures.some((m) => m.id === measure) ? measure : "items";
  const drawn = splitBy ? (crossed.data?.rows ?? []) : rows.slice(0, show === "table" ? undefined : capOf(show));
  const shown = new Set(drawn.map((r) => r.key)).size;
  const settled = !splitBy || (crossed.data !== undefined && !crossed.isError);
  const notes = !settled ? [] : [
    ...(chart && shown < rows.length ? [`Showing the ${shown} largest of ${rows.length} groups.`] : []),
    ...(splitBy && splitBy !== "year" && new Set(drawn.map((r) => r.key2)).size >= thenLimit ? [`Split by ${GROUP_LABELS[splitBy].toLowerCase()} shows its ${thenLimit} largest groups; the others are added up as Other.`] : []),
    ...(chart && (group === "category" || splitBy === "category") ? ["An item with several categories counts in each."] : []),
  ];
  return (
    <div>
      <div className="pb-bar2">
        <label className="pb-field">Show as
          <select value={show} onChange={(e) => setShow(e.target.value as "table" | ChartType)}>
            <option value="table">Table</option>
            {CHARTS.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
        </label>
        {chart && !("pair" in chart) && (
          <label className="pb-field">Measure
            <select value={used} onChange={(e) => setMeasure(e.target.value as Measure)}>
              {measures.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
          </label>
        )}
        {chart && "split" in chart && (
          <label className="pb-field">Split by
            <select value={chosen || (needsSplit ? splitBy : "")} onChange={(e) => setSplit(e.target.value as Group | "")}>
              {!needsSplit && <option value="">None</option>}
              {(Object.keys(GROUP_LABELS) as Group[]).filter((g) => g !== group).map((g) => <option key={g} value={g}>{GROUP_LABELS[g]}</option>)}
            </select>
          </label>
        )}
      </div>
      {splitBy && crossed.isError && <p className="error-text" role="alert">{(crossed.error as Error).message}</p>}
      {!chart ? <StatsTable title={title} rows={rows} onPick={onPick} />
        : splitBy && crossed.isLoading ? <p className="muted" role="status">Loading…</p>
        : splitBy && crossed.isError ? null
        : <Chart type={chart.id} rows={drawn} measure={used} />}
      {notes.map((note) => <p key={note} className="muted">{note}</p>)}
    </div>
  );
}

function VoteLinesTable({ f, page, onPage }: { f: Filters; page: number; onPage: (p: number) => void }) {
  const lines = useQuery({ queryKey: votingStatsKeys.lines(f, page), queryFn: () => votingStatsApi.lines(f, page) });
  const lastPage = lines.data ? Math.max(0, Math.ceil(lines.data.total / PAGE) - 1) : 0;
  useEffect(() => {
    if (lines.data && page > lastPage) onPage(lastPage); // a link or reload with a page beyond the end
  }, [lines.data, page, lastPage, onPage]);
  if (lines.isError) return <p className="error-text" role="alert">{(lines.error as Error).message}</p>;
  if (!lines.data) return <p className="muted" role="status">Loading…</p>;
  const { total, items } = lines.data;
  const last = Math.max(0, Math.ceil(total / PAGE) - 1);
  return (
    <>
      <h2>Vote lines ({n(total)})</h2>
      <div className="pb-table-wrap">
        <table className="pb-table pb-vs-table">
          <thead><tr><th>Date</th><th>Company</th><th>Item</th><th>Category</th><th>Vote</th><th>Against mgmt</th><th>Rationale</th></tr></thead>
          <tbody>
            {items.map((l) => (
              <tr key={l.item_id}>
                <td className="pb-nowrap">{l.meeting_date ? dateText(l.meeting_date) : "–"}</td>
                <td>{l.company}</td>
                <td className="pb-wrap">{l.description || "–"}</td>
                <td>{l.categories.join(", ") || "–"}</td>
                <td>{l.vote ?? "–"}</td>
                <td>{l.against_management ? "Yes" : "No"}</td>
                <td className="pb-wrap">{l.rationale ?? ""}</td>
              </tr>
            ))}
            {items.length === 0 && <tr><td colSpan={7} className="muted">No votes match.</td></tr>}
          </tbody>
        </table>
      </div>
      {total > PAGE && (
        <div className="pb-bar2">
          <button type="button" className="secondary" disabled={page === 0} onClick={() => onPage(page - 1)}>Previous</button>
          <span className="muted">Page {page + 1} of {last + 1}</span>
          <button type="button" className="secondary" disabled={page >= last} onClick={() => onPage(page + 1)}>Next</button>
        </div>
      )}
    </>
  );
}

function CompanyPicker({ scope, picked, seed, onPick }: { scope: Filters; picked: string | undefined; seed: string; onPick: (name: string | null) => void }) {
  const [search, setSearch] = useState(seed);
  useEffect(() => setSearch(seed), [seed]);
  const found = useStats("company", scope, { name: search, limit: 20 }, search.length > 0 && !picked);
  if (picked) {
    return <p className="pb-bar2"><b>{picked}</b><button type="button" className="secondary" onClick={() => onPick(null)}>Change company</button></p>;
  }
  return (
    <div>
      <label className="pb-field">Search company
        <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
      </label>
      {!search && <p className="muted">Pick a company.</p>}
      <ul className="pb-meetings">
        {found.data?.rows.map((r) => (
          <li key={r.key}><button type="button" className="pb-meeting" onClick={() => onPick(r.key)}>{r.key}</button> <span className="muted">{n(r.items)} items</span></li>
        ))}
      </ul>
      {found.data && found.data.rows.length === 0 && <p className="muted">No company matches.</p>}
    </div>
  );
}

/** `#/proxybeacon/analytics?view=overview|company|benchmark|categories`: four fixed views over the one voting store (spec one-voting-store).
 * `only`: this view without the switch, inside Voting Analytics until its page is built (spec voting-dashboards, slices I and J). */
export function VotingStats({ only }: { only?: "company" | "benchmark" | "categories" }) {
  const [params, setParams] = useSearchParams();
  const view = only ?? VIEWS.find((v) => v.id === params.get("view"))?.id ?? "overview";
  const get = (key: string) => params.get(key) ?? undefined;
  const set = (patch: Record<string, string | null>) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const [key, value] of Object.entries({ page: null, ...patch })) {
        if (value) next.set(key, value);
        else next.delete(key);
      }
      return next;
    }, { replace: true });
  const scope: Filters = { year: get("year"), source: get("source"), q: get("q"), againstOnly: params.get("against") === "1" };
  const [search, setSearch] = useState(scope.q ?? "");
  const [against, setAgainst] = useState(scope.againstOnly); // ticks at once; the address follows a render later
  useEffect(() => setAgainst(scope.againstOnly), [scope.againstOnly]);
  const pushed = useRef(scope.q ?? ""); // what this box last wrote to the address; anything else in `q` came from a link
  useEffect(() => {
    if ((scope.q ?? "") !== pushed.current) {
      pushed.current = scope.q ?? "";
      setSearch(pushed.current);
    }
  }, [scope.q]);
  useEffect(() => {
    const timer = setTimeout(() => {
      if (search !== (scope.q ?? "")) {
        pushed.current = search;
        set({ q: search });
      }
    }, 300);
    return () => clearTimeout(timer);
  });
  const setPage = (page: number) => setParams((prev) => { const next = new URLSearchParams(prev); next.set("page", String(page)); return next; }, { replace: true });
  const [error, setError] = useState<string | null>(null);
  const client = useQueryClient();

  const years = useStats("year", {});
  const sources = useStats("source", {});
  const company = get("company");
  const known = useStats("company", { company }, {}, company !== undefined);
  const picked = company && known.data?.rows.length ? company : undefined;
  const filters: Filters = {
    ...scope,
    ...(view === "company" && { company: picked }),
    ...(view === "categories" && { category: get("category") }),
    ...(view === "benchmark" && { region: get("region"), sector: get("sector") }),
  };
  const group = BENCHMARK_GROUPS.find((g) => g.id === params.get("group"))?.id ?? "region";
  const needsCompany = view === "company" && !picked;
  const byYear = useStats("year", filters, {}, !needsCompany && view !== "benchmark" && view !== "dashboards", true);
  const byCategory = useStats("category", { ...filters, category: undefined }, { limit: 100 }, !needsCompany && view !== "benchmark" && view !== "dashboards", true);
  const bench = useStats(group, filters, { sort: "against_pct" }, view === "benchmark", true);
  const sectors = useStats("sector", {}, {}, view === "benchmark" && group === "company");

  const failed = [byYear, byCategory, bench, sectors].find((q) => q.isError);
  if (years.isError) return <p className="error-text" role="alert">{(years.error as Error).message}</p>;
  if (!years.data) return <p className="muted" role="status">Loading…</p>;
  if (years.data.totals.items === 0) return <p className="muted">No voting data is loaded.</p>;

  const save = (format: "csv" | "xlsx") => {
    setError(null);
    downloadFile(votingStatsApi.exportUrl(format, filters), `votes.${format}`).catch((e: Error) => setError(e.message));
  };
  const field = (label: string, key: string, options: string[], all: string) => (
    <label className="pb-field">{label}
      <select value={get(key) ?? ""} onChange={(e) => set({ [key]: e.target.value || null })}>
        <option value="">{all}</option>
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    </label>
  );
  const totals = byYear.data?.totals ?? bench.data?.totals;
  const saveAsDashboard = () => {
    setError(null);
    const widgets = view === "benchmark" ? [tableWidget(group, filters)] : view === "categories" ? [tableWidget("category", { ...filters, category: undefined })] : [tableWidget("year", filters, "bar"), tableWidget("category", { ...filters, category: undefined }, "heatmap")];
    const label = VIEWS.find((v) => v.id === view)!.label;
    dashboardsApi.put({ id: crypto.randomUUID(), title: `${label} ${new Date().toISOString().slice(0, 10)}`, widgets }).then(async (d) => {
      await client.invalidateQueries({ queryKey: dashboardKeys.list() });
      set({ view: "dashboards", id: d.id });
    }, (e: Error) => setError(e.message));
  };
  const tabs = !only && (
    <div className="st-seg" role="group" aria-label="Voting analytics views">
      {VIEWS.map((v) => (
        <button key={v.id} type="button" aria-pressed={v.id === view} onClick={() => set({ view: v.id, id: null })}>{v.label}</button>
      ))}
    </div>
  );
  if (view === "dashboards") {
    return (
      <div className="pb-vs">
        {tabs}
        {error && <p className="error-text" role="alert">{error}</p>}
        <Dashboards onError={setError} />
      </div>
    );
  }

  return (
    <div className="pb-vs">
      {tabs}
      <div className="pb-bar2">
        {field("Year", "year", years.data.rows.map((r) => r.key), "All years")}
        {field("Source", "source", sources.data?.rows.map((r) => r.key) ?? [], "All sources")}
        <label className="pb-field">Search
          <input type="search" value={search} placeholder="Company, ISIN, item, rationale" onChange={(e) => setSearch(e.target.value)} />
        </label>
        <label className="pb-field pb-check-field">
          <input type="checkbox" checked={against} onChange={(e) => { setAgainst(e.target.checked); set({ against: e.target.checked ? "1" : null }); }} />
          Against management only
        </label>
        <button type="button" className="secondary" onClick={() => save("csv")}>Download CSV</button>
        <button type="button" className="secondary" onClick={() => save("xlsx")}>Download Excel</button>
        {(view === "overview" || view === "company") && <VotesReport filters={filters} onError={setError} />}
        {!only && <button type="button" className="secondary" disabled={needsCompany} onClick={saveAsDashboard}>Save as dashboard</button>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {failed && <p className="error-text" role="alert">{(failed.error as Error).message}</p>}

      {view === "company" && (
        <CompanyPicker scope={scope} picked={picked} seed={company && known.data && !known.data.rows.length ? company : ""} onPick={(name) => set({ company: name })} />
      )}
      {view === "benchmark" && (
        <div className="pb-bar2">
          <div className="st-seg" role="group" aria-label="Group by">
            {BENCHMARK_GROUPS.map((g) => (
              <button key={g.id} type="button" aria-pressed={g.id === group} onClick={() => set({ group: g.id })}>{g.label}</button>
            ))}
          </div>
          {group === "company" && field("Region", "region", REGIONS, "All regions")}
          {group === "company" && field("Sector", "sector", sectors.data?.rows.map((r) => r.key) ?? [], "All sectors")}
        </div>
      )}
      {totals && totals.items === 0 && !needsCompany && <p className="muted">No votes match.</p>}
      {totals && totals.items > 0 && !needsCompany && <Figures totals={totals} />}

      {view === "benchmark" && bench.data && (
        <>
          <StatsBlock title={BENCHMARK_GROUPS.find((g) => g.id === group)!.label} group={group} filters={filters} rows={bench.data.rows} sort="against_pct" />
          <p className="muted">Only groups with at least 5 voted items are ranked, highest against % first.</p>
        </>
      )}
      {view === "categories" && byCategory.data && (
        <StatsBlock title="Category" group="category" filters={{ ...filters, category: undefined }} rows={byCategory.data.rows} limit={100} onPick={(key) => set({ category: key })} />
      )}
      {(view === "overview" || view === "company") && !needsCompany && (
        <>
          {byYear.data && <StatsBlock title="Year" group="year" filters={filters} rows={byYear.data.rows} initial="bar" />}
          {byCategory.data && <StatsBlock title="Category" group="category" filters={{ ...filters, category: undefined }} rows={byCategory.data.rows} limit={100} initial="heatmap" />}
        </>
      )}
      {view === "categories" && get("category") && (
        <p className="pb-bar2">Showing {get("category")}<button type="button" className="secondary" onClick={() => set({ category: null })}>Clear category</button></p>
      )}
      {view !== "benchmark" && !needsCompany && <VoteLinesTable f={filters} page={Number(get("page") ?? 0) || 0} onPage={setPage} />}
    </div>
  );
}
