import { useEffect, useMemo, useState } from "react";
import { ChartSpecRenderer } from "../../components/ChartSpecRenderer";
import { getToken } from "../../lib/auth";
import {
  PROGRAMME_IDS,
  PROGRAMME_LABELS,
  buildHeatmapMatrix,
  buildLedgerCsv,
  classifyRiskZone,
  computeMonitorKpis,
  computeProgrammeGapRadar,
  filterIssuers,
  formatBarrierPolarity,
  formatEur,
  pinChartToCanvas,
  sortLedger,
  unpinChart,
  type ChartSpec,
  type HeatmapMode,
  type LedgerSortKey,
  type PinnedChart,
  type PortfolioMonitorIssuer,
  type ProgrammeId,
  type RegionBarrierCell,
} from "../../lib/portfolioMonitor";

type MonitorPayload = {
  currency: "EUR";
  as_of_date: string | null;
  portfolios: { portfolio_id: string; name: string }[];
  region_barriers: RegionBarrierCell[];
  issuers: PortfolioMonitorIssuer[];
};

export function PortfolioMonitor() {
  const [data, setData] = useState<MonitorPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [portfolioId, setPortfolioId] = useState<string>("");
  const [assetClass, setAssetClass] = useState<"all" | "equity" | "fixed_income">("all");
  const [sector, setSector] = useState<string>("");
  const [region, setRegion] = useState<string>("");
  const [hotspotsOnly, setHotspotsOnly] = useState(false);
  const [activeProgramme, setActiveProgramme] = useState<ProgrammeId | null>(null);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<LedgerSortKey>("exposure_eur");
  const [heatmapMode, setHeatmapMode] = useState<HeatmapMode>("sector_programme");
  const [pinned, setPinned] = useState<PinnedChart[]>([]);
  const [askQuestion, setAskQuestion] = useState("");
  const [askAnswer, setAskAnswer] = useState<{ answer_text: string; chart_spec?: ChartSpec | null; cli_command?: string | null } | null>(null);
  const [asking, setAsking] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    const headers: Record<string, string> = {};
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    fetch("/api/portfolio/monitor", { headers })
      .then(async (r) => {
        if (!r.ok) throw new Error(await r.text());
        return (await r.json()) as MonitorPayload;
      })
      .then((payload) => {
        if (alive) {
          setData(payload);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : "Failed to load Portfolio Monitor");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  const filtered = useMemo(
    () =>
      filterIssuers(data?.issuers ?? [], {
        portfolioId: portfolioId || null,
        assetClass,
        sector: sector || null,
        region: region || null,
        hotspotsOnly,
        programmeId: activeProgramme,
        search,
      }),
    [data, portfolioId, assetClass, sector, region, hotspotsOnly, activeProgramme, search],
  );

  const sorted = useMemo(() => sortLedger(filtered, sortBy, "desc"), [filtered, sortBy]);
  const kpis = useMemo(() => computeMonitorKpis(filtered), [filtered]);
  const radar = useMemo(() => computeProgrammeGapRadar(filtered), [filtered]);
  const heatmap = useMemo(
    () => buildHeatmapMatrix(filtered, heatmapMode, data?.region_barriers ?? []),
    [filtered, heatmapMode, data?.region_barriers],
  );

  const topPositionsChart: ChartSpec = useMemo(
    () => ({
      chart_type: "bar",
      title: "Top Portfolio Positions (EUR)",
      subtitle: "Cross-portfolio deterministic rollup",
      currency: "EUR",
      x_field: "label",
      y_field: "value",
      unit: "EUR",
      as_of_date: data?.as_of_date ?? null,
      coverage_pct: kpis.coverage_pct,
      cli_command: "arp portfolio chart --type bar --group-by issuer --metric exposure_eur --top 10",
      data: sortLedger(filtered, "exposure_eur", "desc")
        .slice(0, 10)
        .map((i) => ({ label: i.issuer_name, value: i.aggregated_eur })),
    }),
    [filtered, data?.as_of_date, kpis.coverage_pct],
  );

  const emissionsChart: ChartSpec = useMemo(
    () => ({
      chart_type: "pareto",
      title: "Financed Emissions — Largest Emitters (ktCO2e)",
      subtitle: "Deterministic Pareto concentration",
      currency: "EUR",
      x_field: "label",
      y_field: "value",
      unit: "ktCO2e",
      as_of_date: data?.as_of_date ?? null,
      coverage_pct: kpis.coverage_pct,
      cli_command: "arp portfolio chart --type pareto --group-by issuer --metric financed_emissions --top 10",
      data: sortLedger(filtered, "financed_emissions", "desc")
        .slice(0, 10)
        .map((i) => ({ label: i.issuer_name, value: i.financed_emissions_ktco2e })),
    }),
    [filtered, data?.as_of_date, kpis.coverage_pct],
  );

  async function handleAsk(e: React.FormEvent) {
    e.preventDefault();
    if (!askQuestion.trim()) return;
    setAsking(true);
    try {
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      const tok = getToken();
      if (tok) headers.Authorization = `Bearer ${tok}`;
      const res = await fetch("/api/portfolio/ask", {
        method: "POST",
        headers,
        body: JSON.stringify({ question: askQuestion.trim(), portfolio_ids: portfolioId ? [portfolioId] : [] }),
      });
      if (res.ok) {
        setAskAnswer(await res.json());
      }
    } finally {
      setAsking(false);
    }
  }

  function handleDownloadCsv() {
    const csv = buildLedgerCsv(sorted);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "portfolio_monitor_ledger_eur.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  const sectors = useMemo(() => [...new Set((data?.issuers ?? []).map((i) => i.sector))].sort(), [data]);
  const regions = useMemo(() => [...new Set((data?.issuers ?? []).map((i) => i.region))].sort(), [data]);

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Portfolio Exposure &amp; Risk Monitor</h1>
          <p className="text-sm text-slate-600">
            Single deterministic EUR engine · 6 Engagement Programmes · Live Transition Intel Barriers (H=High feasibility, L=Low feasibility)
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleDownloadCsv}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Export EUR Ledger CSV
          </button>
        </div>
      </div>

      {error && <div className="rounded-md border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}

      {/* 5 EUR KPI Cards */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Total AUM (EUR)</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{formatEur(kpis.total_aum_eur)}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            Eq {formatEur(kpis.equity_eur)} · FI {formatEur(kpis.fixed_income_eur)}
          </div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Financed Emissions</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{kpis.total_financed_emissions_ktco2e.toFixed(1)} ktCO2e</div>
          <div className="mt-0.5 text-[11px] text-slate-500">{kpis.issuer_count} issuers in scope</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Weighted WACI</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{kpis.weighted_waci_tco2e_per_eur_m.toFixed(1)}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">tCO2e / EUR M · Cov {kpis.coverage_pct.toFixed(0)}%</div>
        </div>
        <div className="rounded-lg border border-rose-200 bg-rose-50/40 p-4">
          <div className="text-xs font-medium text-rose-700">Critical Hot-Spots</div>
          <div className="mt-1 text-xl font-bold text-rose-800">{kpis.hotspot_count}</div>
          <div className="mt-0.5 text-[11px] text-rose-600">Risk ≥ 72 &amp; Exposure ≥ €105M</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs font-medium text-slate-500">Avg Walk-vs-Talk Gap</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{kpis.avg_walk_talk_gap.toFixed(1)}</div>
          <div className="mt-0.5 text-[11px] text-slate-500">As of {data?.as_of_date ?? "Latest"}</div>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
        <select
          value={portfolioId}
          onChange={(e) => setPortfolioId(e.target.value)}
          className="rounded border border-slate-300 bg-white px-2.5 py-1.5"
        >
          <option value="">All Funds</option>
          {(data?.portfolios ?? []).map((p) => (
            <option key={p.portfolio_id} value={p.portfolio_id}>
              {p.name}
            </option>
          ))}
        </select>
        <select
          value={assetClass}
          onChange={(e) => setAssetClass(e.target.value as "all" | "equity" | "fixed_income")}
          className="rounded border border-slate-300 bg-white px-2.5 py-1.5"
        >
          <option value="all">All Asset Classes</option>
          <option value="equity">Equity</option>
          <option value="fixed_income">Fixed Income</option>
        </select>
        <select value={sector} onChange={(e) => setSector(e.target.value)} className="rounded border border-slate-300 bg-white px-2.5 py-1.5">
          <option value="">All Sectors</option>
          {sectors.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <select value={region} onChange={(e) => setRegion(e.target.value)} className="rounded border border-slate-300 bg-white px-2.5 py-1.5">
          <option value="">All Regions</option>
          {regions.map((r) => (
            <option key={r} value={r}>{r}</option>
          ))}
        </select>
        <label className="flex items-center gap-1.5 font-medium text-slate-700">
          <input type="checkbox" checked={hotspotsOnly} onChange={(e) => setHotspotsOnly(e.target.checked)} />
          Critical Hot-Spots Only
        </label>
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search issuer, ISIN, LEI..."
          className="ml-auto rounded border border-slate-300 bg-white px-3 py-1.5"
        />
      </div>

      {/* 6 Engagement Programmes Gap Radar */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
        {radar.map((entry) => {
          const active = activeProgramme === entry.programmeId;
          return (
            <button
              key={entry.programmeId}
              type="button"
              onClick={() => setActiveProgramme(active ? null : entry.programmeId)}
              className={`rounded-lg border p-3 text-left transition ${
                active ? "border-teal-600 bg-teal-50" : "border-slate-200 bg-white hover:border-slate-300"
              }`}
            >
              <div className="text-[11px] font-semibold text-slate-700">{PROGRAMME_LABELS[entry.programmeId]}</div>
              <div className="mt-1 text-lg font-bold text-slate-900">{entry.avgGap.toFixed(0)}</div>
              <div className="text-[11px] text-slate-500">{entry.flaggedCount} flagged</div>
            </button>
          );
        })}
      </div>

      {/* Charts + ARP Chat */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <ChartSpecRenderer spec={topPositionsChart} onPin={(s) => setPinned((p) => pinChartToCanvas(p, s) as PinnedChart[])} />
        <ChartSpecRenderer spec={emissionsChart} onPin={(s) => setPinned((p) => pinChartToCanvas(p, s) as PinnedChart[])} />
      </div>

      {/* Pinned Canvas */}
      {pinned.length > 0 && (
        <div className="space-y-2 rounded-lg border border-teal-200 bg-teal-50/40 p-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-teal-800">
            Pinned Visual Canvas ({pinned.length})
          </div>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {pinned.map((item) => (
              <div key={item.id} className="relative">
                <button
                  type="button"
                  onClick={() => setPinned((p) => unpinChart(p, item.id))}
                  className="absolute right-3 top-3 rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600 hover:bg-slate-200"
                >
                  Unpin
                </button>
                <ChartSpecRenderer spec={item.spec} compact />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ARP Chat Prompt */}
      <form onSubmit={handleAsk} className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-600">
          Ask ARP Portfolio Engine (Deterministic EUR ChartSpec)
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            value={askQuestion}
            onChange={(e) => setAskQuestion(e.target.value)}
            placeholder="e.g. Top 5 EUR positions in Utilities or financed emissions by sector"
            className="flex-1 rounded border border-slate-300 px-3 py-1.5 text-sm"
          />
          <button
            type="submit"
            disabled={asking}
            className="rounded bg-teal-700 px-4 py-1.5 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-50"
          >
            {asking ? "Computing..." : "Ask"}
          </button>
        </div>
        {askAnswer && (
          <div className="mt-3 space-y-2">
            <pre className="whitespace-pre-wrap rounded bg-slate-50 p-3 text-xs text-slate-800">{askAnswer.answer_text}</pre>
            {askAnswer.chart_spec && (
              <ChartSpecRenderer
                spec={askAnswer.chart_spec}
                onPin={(s) => setPinned((p) => pinChartToCanvas(p, s) as PinnedChart[])}
                compact
              />
            )}
          </div>
        )}
      </form>

      {/* 4-Mode Heatmap */}
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900">Risk &amp; Transition Barrier Heatmap</h2>
          <div className="flex gap-1 text-xs">
            {(
              [
                ["sector_programme", "Sector × Programme"],
                ["region_programme", "Region × Programme"],
                ["sector_barrier", "Sector × Barrier (R8)"],
                ["issuer_programme", "Top Issuers × Programme"],
              ] as [HeatmapMode, string][]
            ).map(([m, label]) => (
              <button
                key={m}
                type="button"
                onClick={() => setHeatmapMode(m)}
                className={`rounded px-2.5 py-1 ${heatmapMode === m ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        {heatmap.rows.length === 0 ? (
          <p className="text-xs text-slate-500">No matrix cells available for this mode.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  <th className="py-1.5 pr-3">Row</th>
                  {heatmap.cols.map((c) => (
                    <th key={c} className="px-2 py-1.5">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {heatmap.rows.map((r) => (
                  <tr key={r} className="border-b border-slate-100">
                    <td className="py-1.5 pr-3 font-medium text-slate-800">{r}</td>
                    {heatmap.cols.map((c) => {
                      const cell = heatmap.cells.find((x) => x.row === r && x.col === c);
                      const badge = cell?.rating ? formatBarrierPolarity(cell.rating) : null;
                      return (
                        <td key={c} className="px-2 py-1.5 font-mono">
                          {badge ? (
                            <span
                              title={badge.label}
                              className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                                badge.tone === "emerald"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : badge.tone === "amber"
                                    ? "bg-amber-100 text-amber-800"
                                    : "bg-rose-100 text-rose-800"
                              }`}
                            >
                              {badge.rating}
                            </span>
                          ) : (
                            cell?.label ?? "—"
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Sortable Issuer Ledger */}
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900">
            Issuer Exposure &amp; Stewardship Gap Ledger ({sorted.length})
          </h2>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as LedgerSortKey)}
            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs"
          >
            <option value="exposure_eur">Sort: Exposure (EUR)</option>
            <option value="financed_emissions">Sort: Financed Emissions</option>
            <option value="waci">Sort: WACI</option>
            <option value="composite_risk">Sort: Composite Risk</option>
            <option value="walk_talk_gap">Sort: Walk-vs-Talk Gap</option>
            <option value="issuer_name">Sort: Issuer Name</option>
          </select>
        </div>
        {loading ? (
          <div className="py-8 text-center text-sm text-slate-500">Loading portfolio exposure ledger...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  <th className="py-2 pr-3">Issuer</th>
                  <th className="px-2 py-2">Sector / Region</th>
                  <th className="px-2 py-2 text-right">Exposure (EUR)</th>
                  <th className="px-2 py-2 text-right">Emissions (ktCO2e)</th>
                  <th className="px-2 py-2 text-right">WACI</th>
                  <th className="px-2 py-2 text-right">Walk-Talk Gap</th>
                  <th className="px-2 py-2">Zone</th>
                  <th className="px-2 py-2">Action</th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((row) => {
                  const zone = classifyRiskZone(row);
                  return (
                    <tr key={row.company_id} className="border-b border-slate-100 hover:bg-slate-50">
                      <td className="py-2 pr-3 font-medium text-slate-900">{row.issuer_name}</td>
                      <td className="px-2 py-2 text-slate-600">{row.sector} · {row.region}</td>
                      <td className="px-2 py-2 text-right font-mono">{formatEur(row.aggregated_eur)}</td>
                      <td className="px-2 py-2 text-right font-mono">{row.financed_emissions_ktco2e.toFixed(1)}</td>
                      <td className="px-2 py-2 text-right font-mono">{row.waci_tco2e_per_eur_m?.toFixed(1) ?? "—"}</td>
                      <td className="px-2 py-2 text-right font-mono">{row.walk_talk_gap.toFixed(1)}</td>
                      <td className="px-2 py-2">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                            zone === "Hot-Spot"
                              ? "bg-rose-100 text-rose-800"
                              : zone === "Watch"
                                ? "bg-amber-100 text-amber-800"
                                : "bg-emerald-100 text-emerald-800"
                          }`}
                        >
                          {zone}
                        </span>
                      </td>
                      <td className="px-2 py-2">
                        <a
                          href={`#/stewardiq/war-room/${encodeURIComponent(row.company_id)}`}
                          className="font-medium text-teal-700 hover:underline"
                        >
                          War-Room →
                        </a>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Explicit Programme ID Reference for keyboard/screen-reader accessibility */}
      <div className="sr-only">{PROGRAMME_IDS.join(", ")}</div>
    </div>
  );
}
