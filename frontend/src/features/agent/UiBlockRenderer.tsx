import { useMemo, useState } from "react";
import { MiniAppFrame } from "../../components/MiniAppFrame";
import { ActionInspectCard, type KineticActionSpec } from "./ActionInspectCard";
import "./agentOs.css";

export interface LensControl {
  key: string;
  label: string;
  control_type: "slider" | "select" | "toggle";
  default: number | string | boolean;
  min_value?: number | null;
  max_value?: number | null;
  step?: number | null;
  unit?: string | null;
  options?: string[];
}

export interface UiBlock {
  block_id: string;
  tier: 1 | 2 | 3;
  kind:
    | "kpi_grid"
    | "data_table"
    | "vega_chart"
    | "mermaid_diagram"
    | "entity_card"
    | "action_card"
    | "interactive_lens"
    | "miniapp";
  title: string;
  position?: "inline" | "canvas";
  artifact_id?: string | null;
  data: Record<string, unknown>;
  controls?: LensControl[];
}

type Row = Record<string, unknown>;

function isSafeHref(url: unknown): url is string {
  return typeof url === "string" && (url.startsWith("#/") || url.startsWith("https://"));
}

function DataTableBlock({ title, rows }: { title: string; rows: Row[] }) {
  const [query, setQuery] = useState("");
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortAsc, setSortAsc] = useState(true);
  const cols = useMemo(() => (rows.length > 0 ? Object.keys(rows[0]) : []), [rows]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q ? rows.filter((r) => cols.some((c) => String(r[c] ?? "").toLowerCase().includes(q))) : rows;
    if (!sortCol) return list;
    return [...list].sort((a, b) => {
      const av = a[sortCol];
      const bv = b[sortCol];
      if (typeof av === "number" && typeof bv === "number") return sortAsc ? av - bv : bv - av;
      return sortAsc ? String(av ?? "").localeCompare(String(bv ?? "")) : String(bv ?? "").localeCompare(String(av ?? ""));
    });
  }, [rows, cols, query, sortCol, sortAsc]);

  const toggleSort = (col: string) => {
    if (sortCol === col) setSortAsc((v) => !v);
    else { setSortCol(col); setSortAsc(true); }
  };

  return (
    <div className="ag-ui-block">
      <div className="ag-ui-head">
        <h4>{title}</h4>
        <input
          type="search"
          className="ag-ui-filter"
          placeholder={`Filter ${rows.length} rows…`}
          aria-label={`Filter ${title}`}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      <div className="ag-ui-table-wrap" tabIndex={0} role="region" aria-label={title}>
        <table className="ag-ui-table">
          <thead>
            <tr>
              {cols.map((col) => (
                <th
                  key={col}
                  aria-sort={sortCol === col ? (sortAsc ? "ascending" : "descending") : "none"}
                >
                  <button type="button" className="ag-ui-sort" onClick={() => toggleSort(col)}>
                    {col} {sortCol === col ? (sortAsc ? "↑" : "↓") : ""}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map((row, idx) => (
              <tr key={idx}>
                {cols.map((col) => (
                  <td key={col} className={typeof row[col] === "number" ? "ag-num" : undefined}>
                    {row[col] == null ? "—" : String(row[col])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** Tier 2 Interactive Lens: deterministic what-if / scenario controls over bound artifact rows (zero untrusted JS). */
function InteractiveLensBlock({ block }: { block: UiBlock }) {
  const controls = useMemo(() => block.controls ?? [], [block.controls]);
  const [values, setValues] = useState<Record<string, number | string | boolean>>(() =>
    Object.fromEntries((block.controls ?? []).map((c) => [c.key, c.default])),
  );
  const items = useMemo(
    () =>
      (Array.isArray(block.data.items) ? block.data.items : []) as {
        label: string;
        base: number;
        sensitivity?: Record<string, number>;
        option_multipliers?: Record<string, Record<string, number>>;
        unit?: string;
      }[],
    [block.data.items],
  );

  const computed = useMemo(() => {
    return items.map((item) => {
      let val = item.base;
      for (const ctrl of controls) {
        const cur = values[ctrl.key];
        const factor = item.sensitivity?.[ctrl.key] ?? 0;
        if (typeof cur === "number" && typeof ctrl.default === "number" && factor !== 0) {
          val += (cur - ctrl.default) * factor;
        } else if (typeof cur === "boolean" && cur && factor !== 0) {
          val += factor;
        } else if (typeof cur === "string" && item.option_multipliers?.[ctrl.key]?.[cur] != null) {
          val *= item.option_multipliers[ctrl.key][cur];
        }
      }
      return { ...item, value: Math.round(val * 100) / 100 };
    });
  }, [items, controls, values]);

  return (
    <div className="ag-ui-block ag-lens">
      <div className="ag-ui-head">
        <h4>{block.title}</h4>
        <span className="ag-prov-chip">Interactive scenario</span>
      </div>
      <div className="ag-lens-controls">
        {controls.map((ctrl) => (
          <label key={ctrl.key} className="ag-lens-ctrl">
            <span>
              {ctrl.label}: <b>{String(values[ctrl.key])}{ctrl.unit ? ` ${ctrl.unit}` : ""}</b>
            </span>
            {ctrl.control_type === "slider" && (
              <input
                type="range"
                aria-label={ctrl.label}
                min={ctrl.min_value ?? 0}
                max={ctrl.max_value ?? 100}
                step={ctrl.step ?? 1}
                value={Number(values[ctrl.key])}
                onChange={(e) => setValues((prev) => ({ ...prev, [ctrl.key]: Number(e.target.value) }))}
              />
            )}
            {ctrl.control_type === "select" && (
              <select
                aria-label={ctrl.label}
                value={String(values[ctrl.key] ?? "")}
                onChange={(e) => setValues((prev) => ({ ...prev, [ctrl.key]: e.target.value }))}
              >
                {(ctrl.options ?? []).map((opt) => (
                  <option key={opt} value={opt}>{opt}</option>
                ))}
              </select>
            )}
            {ctrl.control_type === "toggle" && (
              <input
                type="checkbox"
                aria-label={ctrl.label}
                checked={Boolean(values[ctrl.key])}
                onChange={(e) => setValues((prev) => ({ ...prev, [ctrl.key]: e.target.checked }))}
              />
            )}
          </label>
        ))}
      </div>
      <div className="ag-kpi-grid" aria-live="polite">
        {computed.map((item) => (
          <div key={item.label} className="ag-kpi-tile">
            <span>{item.label}</span>
            <strong className="ag-num">
              {item.value.toLocaleString("en-US")}
              {item.unit ? ` ${item.unit}` : ""}
            </strong>
          </div>
        ))}
      </div>
    </div>
  );
}

function VegaChartBlock({ title, data }: { title: string; data: Record<string, unknown> }) {
  const rawSeries = Array.isArray(data.values)
    ? (data.values as { label?: unknown; value?: unknown }[])
    : Array.isArray((data.spec as { data?: { values?: unknown[] } } | undefined)?.data?.values)
      ? ((data.spec as { data: { values: { label?: unknown; value?: unknown }[] } }).data.values)
      : [];
  const bars = rawSeries
    .map((d, i) => ({
      label: String(d.label ?? Object.values(d)[0] ?? `Item ${i + 1}`),
      value: Number(d.value ?? Object.values(d).find((v) => typeof v === "number") ?? 0),
    }))
    .filter((b) => Number.isFinite(b.value));
  const maxVal = Math.max(...bars.map((b) => Math.abs(b.value)), 1);

  return (
    <div className="ag-ui-block">
      <div className="ag-ui-head"><h4>{title}</h4></div>
      {bars.length > 0 ? (
        <div className="ag-chart-bars" role="list" aria-label={title}>
          {bars.map((b) => (
            <div key={b.label} className="ag-chart-row" role="listitem">
              <span>{b.label}</span>
              <div className="ag-chart-track">
                <div className="ag-chart-fill" style={{ width: `${Math.min(100, (Math.abs(b.value) / maxVal) * 100)}%` }} />
              </div>
              <strong className="ag-num">{b.value.toLocaleString("en-US")}</strong>
            </div>
          ))}
        </div>
      ) : (
        <pre className="ag-diagram-pre">{JSON.stringify(data.spec ?? data, null, 2)}</pre>
      )}
    </div>
  );
}

/** 3-Tier Generative UI Renderer: Tier 1 declarative widgets, Tier 2 Interactive Lenses, Tier 3 themed MiniApp v2. */
export function UiBlockRenderer({
  blocks,
  onAsk,
  onPin,
}: {
  blocks: UiBlock[];
  onAsk?: (question: string) => void;
  onPin?: (block: UiBlock) => void;
}) {
  if (!blocks.length) return null;
  return (
    <div className="ag-ui-stack">
      {blocks.map((block) => (
        <div key={block.block_id} className="ag-ui-slot">
          {block.kind === "kpi_grid" && (
            <div className="ag-ui-block">
              <div className="ag-ui-head"><h4>{block.title}</h4></div>
              <div className="ag-kpi-grid">
                {((block.data.items as { label: string; value: string | number }[]) ?? []).map((k, i) => (
                  <div key={i} className="ag-kpi-tile">
                    <span>{k.label}</span>
                    <strong className="ag-num">{String(k.value)}</strong>
                  </div>
                ))}
              </div>
            </div>
          )}
          {block.kind === "data_table" && (
            <DataTableBlock title={block.title} rows={(block.data.rows as Row[]) ?? []} />
          )}
          {block.kind === "vega_chart" && <VegaChartBlock title={block.title} data={block.data} />}
          {block.kind === "mermaid_diagram" && (
            <div className="ag-ui-block">
              <div className="ag-ui-head"><h4>{block.title}</h4></div>
              <pre className="ag-diagram-pre" aria-label={block.title}>
                {String(block.data.mermaid ?? block.data.source ?? "")}
              </pre>
            </div>
          )}
          {block.kind === "interactive_lens" && <InteractiveLensBlock key={block.block_id} block={block} />}
          {block.kind === "entity_card" && (
            <div className="ag-ui-block ag-entity-card">
              <div className="ag-ui-head">
                <h4>{block.title}</h4>
                {isSafeHref(block.data.href) && (
                  <a className="ag-action-link" href={block.data.href}>Open in {String(block.data.workspace ?? "ARP")}</a>
                )}
              </div>
              {typeof block.data.summary === "string" && <p className="ag-action-summary">{block.data.summary}</p>}
            </div>
          )}
          {block.kind === "action_card" && (
            <ActionInspectCard action={block.data as unknown as KineticActionSpec} />
          )}
          {block.kind === "miniapp" && (
            <div className="ag-ui-block">
              <div className="ag-ui-head"><h4>{block.title}</h4></div>
              <MiniAppFrame
                title={block.title}
                html={String(block.data.html ?? "")}
                asks={(block.data.asks as string[]) ?? []}
                onAsk={(q) => onAsk?.(q)}
              />
            </div>
          )}
          {onPin && (
            <button type="button" className="secondary ag-pin-btn" onClick={() => onPin(block)}>
              Pin to Canvas
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
