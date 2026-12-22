import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { CHARTS, Chart, MEASURES, type Measure } from "./voteCharts";
import { dashboardKeys, dashboardsApi, downloadExport, widgetRows, type Dashboard, type ExportFormat, type Widget, type WidgetFilters } from "./dashboards";
import { StatsTable } from "./StatsTable";
import { GROUP_LABELS, votingStatsApi, votingStatsKeys, type Group } from "./votingStats";

const FORMATS: { id: ExportFormat; label: string }[] = [
  { id: "xlsx", label: "XLSX" },
  { id: "pptx", label: "PPTX" },
  { id: "docx", label: "DOCX" },
  { id: "pdf", label: "PDF" },
];
const GROUPS = Object.keys(GROUP_LABELS) as Group[];
const NO_FILTERS: WidgetFilters = { year: [], company: [], category: [], country: [], region: [], sector: [], source: [], proponent: [], fund: [], legal_entity: [], against_only: false, q: null };

function ExportButtons({ label, title, widgets, onError }: { label: string; title: string; widgets: Widget[]; onError: (message: string) => void }) {
  const [busy, setBusy] = useState<ExportFormat | null>(null);
  const run = (format: ExportFormat) => {
    setBusy(format);
    downloadExport(title, widgets, format).catch((e: Error) => onError(e.message)).finally(() => setBusy(null));
  };
  return (
    <span role="group" aria-label={label} className="pb-export">
      <span className="muted">Export</span>
      {FORMATS.map((f) => (
        <button key={f.id} type="button" className="secondary" disabled={busy !== null || widgets.length === 0} onClick={() => run(f.id)}>{busy === f.id ? "…" : f.label}</button>
      ))}
    </span>
  );
}

function WidgetCard({ widget, first, last, onEdit, onRemove, onMove, onError }: {
  widget: Widget; first: boolean; last: boolean; onEdit: () => void; onRemove: () => void; onMove: (by: -1 | 1) => void; onError: (message: string) => void;
}) {
  const [asTable, setAsTable] = useState(false);
  const rows = useQuery({ queryKey: dashboardKeys.widget(widget), queryFn: () => widgetRows(widget) });
  const chart = CHARTS.find((c) => c.id === widget.chart);
  const table = asTable || !chart;
  return (
    <section className="pb-widget" aria-label={widget.title}>
      <div className="pb-bar2">
        <h3>{widget.title}</h3>
        {chart && (
          <div className="st-seg" role="group" aria-label={`${widget.title} shown as`}>
            <button type="button" aria-pressed={!table} onClick={() => setAsTable(false)}>Chart</button>
            <button type="button" aria-pressed={table} onClick={() => setAsTable(true)}>Table</button>
          </div>
        )}
        <button type="button" className="secondary" onClick={onEdit}>Edit</button>
        <button type="button" className="secondary" disabled={first} aria-label={`Move ${widget.title} up`} onClick={() => onMove(-1)}>↑</button>
        <button type="button" className="secondary" disabled={last} aria-label={`Move ${widget.title} down`} onClick={() => onMove(1)}>↓</button>
        <button type="button" className="secondary" onClick={onRemove}>Remove</button>
        <ExportButtons label={`Export ${widget.title}`} title={widget.title} widgets={[widget]} onError={onError} />
      </div>
      {rows.isError && <p className="error-text" role="alert">{(rows.error as Error).message}</p>}
      {rows.data && (table
        ? <StatsTable title={GROUP_LABELS[widget.group_by]} title2={widget.then_by ? GROUP_LABELS[widget.then_by] : undefined} rows={rows.data} />
        : <Chart type={chart!.id} rows={rows.data} measure={widget.measure as Measure} />)}
      {!rows.data && !rows.isError && <p className="muted" role="status">Loading…</p>}
    </section>
  );
}

function WidgetForm({ initial, onSave, onCancel }: { initial: Widget | null; onSave: (w: Widget) => void; onCancel: () => void }) {
  const [w, setW] = useState<Widget>(initial ?? { title: "", group_by: "year", measure: "items", chart: "table", filters: NO_FILTERS });
  const years = useQuery({ queryKey: votingStatsKeys.stats("year", {}, {}), queryFn: () => votingStatsApi.stats("year", {}) });
  const sources = useQuery({ queryKey: votingStatsKeys.stats("source", {}, {}), queryFn: () => votingStatsApi.stats("source", {}) });
  const funds = useQuery({ queryKey: votingStatsKeys.funds(), queryFn: votingStatsApi.funds });
  const chart = CHARTS.find((c) => c.id === w.chart);
  const needsSplit = chart !== undefined && "needsSplit" in chart;
  const canSplit = chart === undefined ? true : "split" in chart;
  const then = w.then_by && w.then_by !== w.group_by ? w.then_by : needsSplit ? (w.group_by === "year" ? "category" : "year") : null;
  const set = (patch: Partial<Widget>) => setW((prev) => ({ ...prev, ...patch }));
  const filter = (patch: Partial<WidgetFilters>) => setW((prev) => ({ ...prev, filters: { ...prev.filters, ...patch } }));
  const pick = (value: string) => (value ? [value] : []);
  const entities = [...new Set((funds.data ?? []).map((f) => f.legal_entity).filter((e): e is string => !!e))];
  const title = w.title.trim() || `${GROUP_LABELS[w.group_by]}${then ? ` by ${GROUP_LABELS[then].toLowerCase()}` : ""}`;
  return (
    <form className="pb-bar2 pb-widget-form" aria-label="Widget" onSubmit={(e) => { e.preventDefault(); onSave({ ...w, title, then_by: canSplit ? then : null }); }}>
      <label className="pb-field">Widget title
        <input value={w.title} placeholder="Items by year" onChange={(e) => set({ title: e.target.value })} />
      </label>
      <label className="pb-field">Group by
        <select value={w.group_by} onChange={(e) => set({ group_by: e.target.value as Group })}>
          {GROUPS.map((g) => <option key={g} value={g}>{GROUP_LABELS[g]}</option>)}
        </select>
      </label>
      <label className="pb-field">Show as
        <select value={w.chart} onChange={(e) => set({ chart: e.target.value as Widget["chart"] })}>
          <option value="table">Table</option>
          {CHARTS.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </select>
      </label>
      {chart && (
        <label className="pb-field">Measure
          <select value={w.measure} onChange={(e) => set({ measure: e.target.value as Widget["measure"] })}>
            {MEASURES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        </label>
      )}
      {canSplit && (
        <label className="pb-field">Split by
          <select value={then ?? ""} onChange={(e) => set({ then_by: (e.target.value || null) as Group | null })}>
            {!needsSplit && <option value="">None</option>}
            {GROUPS.filter((g) => g !== w.group_by).map((g) => <option key={g} value={g}>{GROUP_LABELS[g]}</option>)}
          </select>
        </label>
      )}
      <label className="pb-field">Year
        <select value={w.filters.year?.[0] ?? ""} onChange={(e) => filter({ year: e.target.value ? [Number(e.target.value)] : [] })}>
          <option value="">All years</option>
          {years.data?.rows.map((r) => <option key={r.key} value={r.key}>{r.key}</option>)}
        </select>
      </label>
      <label className="pb-field">Source
        <select value={w.filters.source?.[0] ?? ""} onChange={(e) => filter({ source: pick(e.target.value) })}>
          <option value="">All sources</option>
          {sources.data?.rows.map((r) => <option key={r.key} value={r.key}>{r.key}</option>)}
        </select>
      </label>
      <label className="pb-field">Legal entity
        <select value={w.filters.legal_entity?.[0] ?? ""} onChange={(e) => filter({ legal_entity: pick(e.target.value) })}>
          <option value="">All entities</option>
          {entities.map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
      </label>
      <label className="pb-field">Fund
        <select value={w.filters.fund?.[0] ?? ""} onChange={(e) => filter({ fund: pick(e.target.value) })}>
          <option value="">All funds</option>
          {funds.data?.map((f) => <option key={f.fund_id} value={f.fund_id}>{f.name}</option>)}
        </select>
      </label>
      <label className="pb-field pb-check-field">
        <input type="checkbox" checked={!!w.filters.against_only} onChange={(e) => filter({ against_only: e.target.checked })} />
        Against management only
      </label>
      <button type="submit">{initial ? "Update widget" : "Add widget"}</button>
      <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
    </form>
  );
}

/** The `Dashboards` tab: custom dashboards of widgets, each a `/votes/stats` query as a table or a chart, exportable whole or per widget. */
export function Dashboards({ onError }: { onError: (message: string | null) => void }) {
  const [params, setParams] = useSearchParams();
  const id = params.get("id") ?? "";
  const client = useQueryClient();
  const list = useQuery({ queryKey: dashboardKeys.list(), queryFn: dashboardsApi.list });
  const saved = useQuery({ queryKey: dashboardKeys.one(id), queryFn: () => dashboardsApi.get(id), enabled: id !== "" && list.data?.some((d) => d.id === id) === true });
  const [draft, setDraft] = useState<Dashboard | null>(null);
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const shown = draft?.id === id ? draft : saved.data && saved.data.id === id ? saved.data : null;
  const go = (next: string) => setParams((prev) => { const p = new URLSearchParams(prev); if (next) p.set("id", next); else p.delete("id"); return p; }, { replace: true });
  const edit = (patch: Partial<Dashboard>) => shown && setDraft({ ...shown, ...patch });
  const fail = (e: Error) => onError(e.message);

  const create = () => {
    const fresh: Dashboard = { id: crypto.randomUUID(), title: "New dashboard", widgets: [] };
    setDraft(fresh);
    setEditing(null);
    go(fresh.id);
  };
  const save = () => {
    if (!shown) return;
    onError(null);
    dashboardsApi.put(shown).then(async (d) => {
      setDraft(null);
      client.setQueryData(dashboardKeys.one(d.id), d);
      await client.invalidateQueries({ queryKey: dashboardKeys.list() });
    }, fail);
  };
  const remove = () => {
    if (!shown) return;
    const gone = shown.id;
    const stored = list.data?.some((d) => d.id === gone);
    (stored ? dashboardsApi.remove(gone) : Promise.resolve()).then(async () => {
      setDraft(null);
      go("");
      await client.invalidateQueries({ queryKey: dashboardKeys.list() });
    }, fail);
  };
  const setWidgets = (widgets: Widget[]) => edit({ widgets });
  const move = (i: number, by: -1 | 1) => {
    if (!shown) return;
    const next = [...shown.widgets];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    setWidgets(next);
  };

  if (list.isError) return <p className="error-text" role="alert">{(list.error as Error).message}</p>;
  return (
    <div className="pb-dash">
      <div className="pb-bar2">
        <label className="pb-field">Dashboard
          <select value={id} onChange={(e) => { setDraft(null); setEditing(null); go(e.target.value); }}>
            <option value="">{list.data?.length || draft ? "Choose…" : "None yet"}</option>
            {draft && !list.data?.some((d) => d.id === draft.id) && <option value={draft.id}>{draft.title} (unsaved)</option>}
            {list.data?.map((d) => <option key={d.id} value={d.id}>{d.title} ({d.widgets})</option>)}
          </select>
        </label>
        <button type="button" onClick={create}>+ New dashboard</button>
        {shown && (
          <>
            <label className="pb-field">Title
              <input value={shown.title} onChange={(e) => edit({ title: e.target.value })} />
            </label>
            <button type="button" disabled={!shown.title.trim() || draft === null} onClick={save}>Save</button>
            <button type="button" className="secondary" onClick={remove}>Delete dashboard</button>
            <ExportButtons label="Export dashboard" title={shown.title} widgets={shown.widgets} onError={onError} />
          </>
        )}
      </div>
      {!shown && <p className="muted">{id && saved.isLoading ? "Loading…" : "Pick a dashboard or start a new one."}</p>}
      {shown && (
        <>
          {shown.widgets.map((w, i) => (
            editing === i
              ? <WidgetForm key={i} initial={w} onCancel={() => setEditing(null)} onSave={(next) => { setWidgets(shown.widgets.map((x, j) => (j === i ? next : x))); setEditing(null); }} />
              : <WidgetCard key={`${i}:${w.title}`} widget={w} first={i === 0} last={i === shown.widgets.length - 1} onEdit={() => setEditing(i)}
                  onRemove={() => setWidgets(shown.widgets.filter((_, j) => j !== i))} onMove={(by) => move(i, by)} onError={onError} />
          ))}
          {shown.widgets.length === 0 && editing !== "new" && <p className="muted">No widgets yet.</p>}
          {editing === "new"
            ? <WidgetForm initial={null} onCancel={() => setEditing(null)} onSave={(w) => { setWidgets([...shown.widgets, w]); setEditing(null); }} />
            : <button type="button" onClick={() => setEditing("new")}>+ Add widget</button>}
        </>
      )}
    </div>
  );
}
