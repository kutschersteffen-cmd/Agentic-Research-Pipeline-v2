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
      <div className="ag-ui-table-wrap">
        <table className="ag-ui-table">
          <thead>
            <tr>
              {cols.map((col) => (
                <th key={col}>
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
      <div className="ag-kpi-grid">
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
          {block.kind === "interactive_lens" && <InteractiveLensBlock block={block} />}
          {block.kind === "entity_card" && (
            <div className="ag-ui-block ag-entity-card">
              <div className="ag-ui-head">
                <h4>{block.title}</h4>
                {typeof block.data.href === "string" && (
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
