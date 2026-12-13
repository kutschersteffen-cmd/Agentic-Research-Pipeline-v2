import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import { usePortfolioPane } from "../../context/usePortfolioPane";
import { useMe } from "../../lib/reviewer";
import { errorDetail } from "../../lib/themeLayers";
import {
  csvName, downloadCsv, GROUPS, MAX_MEASURES, measureProblem, metricSections, seriesCsv, SHOWS, tableCsv,
  type Analytics, type AnalyticsView, type GroupBy, type Show,
} from "../../lib/portfolioAnalytics";
import { screenRulesApi } from "../../lib/screenRules";
import { AnalyticsOutput } from "./AnalyticsOutput";
import { NameDialog, RuleFilter, SendBar, type Destination } from "./AnalyticsSend";

const NO_ACCESS = "Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.";
const SERIES_MONTHS = 6;

/** A 403 from the analytics endpoints: the caller lacks the `holdings_reader` grant. */
class NoHoldingsAccess extends Error {}

async function figures<T>(call: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const result = await call;
  if (result.response.status === 403) throw new NoHoldingsAccess();
  return unwrap(result);
}

/** Pick the measures a view shows; the metrics sit under headings by domain, `null` as Other. */
function MeasurePicker({ ids, onToggle }: { ids: string[]; onToggle: (id: string) => void }) {
  const metrics = useQuery({ queryKey: ["semantic-metrics"], queryFn: async () => unwrap(await typedApi.GET("/api/semantic/metrics")) });
  const [find, setFind] = useState("");
  if (metrics.isError) return <p className="error-text" role="alert">The measures could not be loaded: {errorDetail(metrics.error)}</p>;
  const shown = (metrics.data ?? []).filter((m) => ids.includes(m.field_id) || m.name.toLowerCase().includes(find.trim().toLowerCase()));
  return (
    <div id="analytics-measures" className="measure-picker" role="group" aria-label="Measures" tabIndex={-1}>
      <input type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a measure" aria-label="Find a measure" />
      <div className="measure-list">
      {metricSections(shown).map(([h, group]) => (
        <div key={h}>
          <p className="field-label">{h}</p>
          <div className="chip-row">
            {group.map((m) => {
              const pressed = ids.includes(m.field_id);
              return (
                <button key={m.field_id} type="button" className="analytics-chip" aria-pressed={pressed} disabled={!pressed && ids.length >= MAX_MEASURES} title={m.field_id} onClick={() => onToggle(m.field_id)}>
                  {m.name}
                </button>
              );
            })}
          </div>
        </div>
      ))}
      </div>
    </div>
  );
}

/** The Analytics tab of Portfolio analytics (spec design-studio-redesign, slice 3): any catalog metric for the portfolios
 * picked in the page's pane, as a table, bars, a scatter or a line over month-ends. */
export function PortfolioAnalytics({ onSendUniverse }: { onSendUniverse?: (to: Destination, path: string, count: number) => Promise<void> | void }) {
  const { selectedPortfolioIds, effectiveAsOf, portfolios } = usePortfolioPane();
  const me = useMe();
  const client = useQueryClient();
  const views = useQuery({ queryKey: ["analytics-views"], queryFn: async () => unwrap(await typedApi.GET("/api/design-studio/analytics-views")).views });
  const [viewId, setViewId] = useState<string | null>(null);
  const [measures, setMeasures] = useState<string[]>([]);
  const [groupBy, setGroupBy] = useState<GroupBy>("company_id");
  const [show, setShow] = useState<Show>("table");
  const [saving, setSaving] = useState(false);
  const [ruleIds, setRuleIds] = useState<string[]>([]);
  const [match, setMatch] = useState<"any" | "all">("any");
  const opened = useRef(false);

  function open(v: AnalyticsView) {
    setViewId(v.view_id);
    setMeasures(v.metric_ids);
    setGroupBy(v.show === "series" ? "portfolio_id" : v.group_by);
    setShow(v.show);
  }
  useEffect(() => {
    if (views.data && !opened.current) {
      opened.current = true;
      open(views.data[0]);
    }
  }, [views.data]);

  const rules = useQuery({ queryKey: ["screen-rules"], queryFn: screenRulesApi.list });
  const ratified = (rules.data ?? []).filter((r) => r.status === "ratified");
  const portfolioIds = selectedPortfolioIds.length ? [...new Set(selectedPortfolioIds)] : null;
  const byCompany = groupBy === "company_id" && show !== "series";
  const activeRules = byCompany ? ruleIds : [];
  const problem = measureProblem(show, measures.length);
  const ready = opened.current && !problem && measures.length > 0;
  const table = useQuery({
    queryKey: ["analytics", portfolioIds, measures, groupBy, effectiveAsOf ?? null, activeRules, match],
    enabled: ready && show !== "series",
    retry: false,
    queryFn: () => figures(typedApi.POST("/api/design-studio/analytics", { body: { portfolio_ids: portfolioIds, metric_ids: measures, group_by: groupBy, as_of: effectiveAsOf ?? null, rule_ids: activeRules, match } })),
  });
  const series = useQuery({
    queryKey: ["analytics-series", portfolioIds, measures[0]],
    enabled: ready && show === "series",
    retry: false,
    queryFn: () => figures(typedApi.POST("/api/design-studio/analytics/series", { body: { portfolio_ids: portfolioIds, metric_id: measures[0], months: SERIES_MONTHS } })),
  });
  const active = show === "series" ? series : table;
  const saved = useMutation({
    mutationFn: async (name: string) => unwrap(await typedApi.POST("/api/design-studio/analytics-views", { body: { name, metric_ids: measures, group_by: groupBy, show } })),
    onSuccess: (view) => {
      client.invalidateQueries({ queryKey: ["analytics-views"] });
      setViewId(view.view_id);
    },
  });
  const deleted = useMutation({
    mutationFn: async (id: string) => unwrap(await typedApi.DELETE("/api/design-studio/analytics-views/{view_id}", { params: { path: { view_id: id } } })),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["analytics-views"] });
      if (views.data) open(views.data[0]);
    },
  });

  const current = views.data?.find((v) => v.view_id === viewId);
  const toggle = (id: string) => setMeasures((ms) => (ms.includes(id) ? ms.filter((m) => m !== id) : [...ms, id]));
  const toggleRule = (id: string) => setRuleIds((ids) => (ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id]));
  const pane = portfolios.find((p) => p.portfolio_id === selectedPortfolioIds[0])?.name ?? "All portfolios";
  const exportCsv = () => downloadCsv(show === "series" ? seriesCsv(series.data!) : tableCsv(table.data as Analytics), csvName(effectiveAsOf));
  const noAccess = active.error instanceof NoHoldingsAccess;

  return (
    <section aria-label="Analytics" className="analytics-tab">
      {views.isError && <p className="error-text" role="alert">The views could not be loaded: {errorDetail(views.error)}</p>}
      <div className="view-toggle" role="group" aria-label="Views">
        {views.data?.map((v) => (
          <button key={v.view_id} type="button" aria-pressed={v.view_id === viewId} onClick={() => open(v)}>{v.name}</button>
        ))}
      </div>
      <div className="analytics-controls">
        <label className="field-label">
          Group by
          <select value={groupBy} disabled={show === "series"} onChange={(e) => setGroupBy(e.target.value as GroupBy)}>
            {GROUPS.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
        </label>
        <label className="field-label">
          Show
          <select value={show} onChange={(e) => { const next = e.target.value as Show; setShow(next); if (next === "series") setGroupBy("portfolio_id"); }}>
            {SHOWS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        </label>
        <button type="button" onClick={() => document.getElementById("analytics-measures")?.focus()}>Measures, {measures.length}</button>
        <button type="button" onClick={() => setSaving(true)} disabled={!!problem || measures.length === 0}>Save view</button>
        <button type="button" onClick={exportCsv} disabled={!active.data}>Export CSV</button>
        {current?.author && current.author === me?.user_id && <button type="button" onClick={() => deleted.mutate(current.view_id)}>Delete view</button>}
      </div>
      {byCompany && <RuleFilter rules={ratified} pressed={ruleIds} onToggle={toggleRule} match={match} onMatch={setMatch} />}
      <MeasurePicker ids={measures} onToggle={toggle} />
      <div aria-live="polite">
        {problem && <p className="muted">{problem}</p>}
        {!problem && measures.length === 0 && <p className="muted">Pick at least one measure.</p>}
        {!problem && active.isFetching && <p className="muted" role="status">Loading the figures…</p>}
        {noAccess && <p className="error-text" role="alert">{NO_ACCESS}</p>}
        {active.isError && !noAccess && <p className="error-text" role="alert">The figures could not be loaded: {errorDetail(active.error)}</p>}
        {deleted.isError && <p className="error-text" role="alert">{errorDetail(deleted.error)}</p>}
      </div>
      {!problem && active.data && <AnalyticsOutput show={show} analytics={table.data} series={series.data} ruleNames={activeRules.length ? Object.fromEntries(ratified.map((r) => [r.rule_id, r.name])) : undefined} />}
      {byCompany && table.data && (
        <SendBar rows={table.data.rows} filtering={activeRules.length > 0} defaultName={`${pane} ${effectiveAsOf ?? "latest"}`} onSendUniverse={onSendUniverse}
          scopeKey={JSON.stringify([activeRules, match, portfolioIds, effectiveAsOf, groupBy])} />
      )}
      {saving && <NameDialog title="Save view" submit="Save" onClose={() => setSaving(false)} onSave={async (name) => { await saved.mutateAsync(name); }} />}
    </section>
  );
}
