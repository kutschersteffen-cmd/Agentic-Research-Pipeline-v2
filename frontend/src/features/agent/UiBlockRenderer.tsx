import { useMemo, useState } from "react";
import { MiniAppFrame } from "../../components/MiniAppFrame";
import { widgetPng } from "../../components/charts/chartPng";
import { paletteStyle } from "../../components/charts/palettes";
import { WIDGET_CHARTS, type Figure, type WidgetChartType } from "../../components/charts/widget/figure";
import { WidgetChart } from "../../components/charts/widget/WidgetChart";
import type { TurnChartImage } from "../../lib/turnExport";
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

export interface OutputProposal {
  proposed_format: string;
  selected_format: string;
  format_label: string;
  format_label_de?: string;
  format_locked?: boolean;
  reason?: string;
  disclosure_mode?: "internal" | "external";
  proposed_chart?: string;
  selected_chart?: string;
  allowed_charts?: string[];
  deck_preset?: { profile: string; purpose: string; detail: string; max_slides: number };
  alternatives?: { id: string; label: string; label_de?: string; description?: string; disclosure_mode?: string; recommended?: boolean }[];
}

export interface UiBlock {
  block_id: string;
  tier: 1 | 2 | 3;
  kind:
    | "kpi_grid"
    | "dashboard_chart"
    | "data_table"
    | "vega_chart"
    | "mermaid_diagram"
    | "callout"
    | "timeline"
    | "tabs"
    | "accordion"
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
const CHART_LABELS: Record<string, string> = {
  ...Object.fromEntries(WIDGET_CHARTS.map((c) => [c.id, c.label])),
  waterfall: "Waterfall",
  flow: "Flow",
  table: "Table",
};
const WIDGET_IDS = new Set<string>(WIDGET_CHARTS.map((c) => c.id));

function isSafeHref(url: unknown): url is string {
  return typeof url === "string" && (url.startsWith("#/") || url.startsWith("https://"));
}

function toWidgetFigure(raw: unknown, fallbackTitle: string): Figure | null {
  if (!raw || typeof raw !== "object") return null;
  const f = raw as Record<string, unknown>;
  if (!Array.isArray(f.rows) || !Array.isArray(f.series) || f.rows.length === 0 || f.series.length === 0) return null;
  return {
    title: typeof f.title === "string" ? f.title : fallbackTitle,
    rows: f.rows as Figure["rows"],
    series: f.series as Figure["series"],
    format: (v: number) => (Math.abs(v) >= 1000 ? v.toLocaleString("en-US", { maximumFractionDigits: 0 }) : v.toLocaleString("en-US", { maximumFractionDigits: 2 })),
    ordered: Boolean(f.ordered),
    overTime: Boolean(f.overTime),
    additive: Boolean(f.additive),
    compared: Boolean(f.compared),
  };
}

/** Rasterize active ARP dashboard chart blocks to PNGs so Word/PDF/PPTX/HTML exports embed the user's chosen chart. */
export async function rasterizeDashboardBlocks(
  blocks: UiBlock[],
  chartOverrides: Record<string, string> = {},
): Promise<TurnChartImage[]> {
  const out: TurnChartImage[] = [];
  for (const b of blocks) {
    if (b.kind !== "dashboard_chart") continue;
    const chosen = chartOverrides[b.block_id] ?? String(b.data.selected_chart ?? b.data.proposed_chart ?? "ranking");
    if (!WIDGET_IDS.has(chosen)) continue;
    const fig = toWidgetFigure(b.data.figure, b.title);
    if (!fig) continue;
    try {
      const png = await widgetPng(chosen as WidgetChartType, fig, paletteStyle("App"));
      if (png) out.push({ title: b.title, chart_type: chosen, png_base64: png });
    } catch {
      /* jsdom or headless browsers without canvas fall back cleanly to server rendering */
    }
  }
  return out;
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

function DashboardChartBlock({
  block,
  overrideType,
  onChartChange,
}: {
  block: UiBlock;
  overrideType?: string;
  onChartChange?: (blockId: string, chartType: string) => void;
}) {
  const proposed = String(block.data.proposed_chart ?? "ranking");
  const initial = overrideType ?? String(block.data.selected_chart ?? proposed);
  const [selected, setSelected] = useState<string>(initial);
  const active = overrideType ?? selected;
  const allowed = Array.isArray(block.data.allowed_charts) && block.data.allowed_charts.length > 0
    ? (block.data.allowed_charts as string[])
    : ["ranking", "bar", "lollipop", "table"];
  const fig = useMemo(() => toWidgetFigure(block.data.figure, block.title), [block.data.figure, block.title]);
  const rows = (block.data.rows as Row[]) ?? [];

  const choose = (next: string) => {
    setSelected(next);
    onChartChange?.(block.block_id, next);
  };

  return (
    <div className="ag-ui-block ag-dash-chart" style={paletteStyle("App")}>
      <div className="ag-ui-head">
        <div>
          <h4>{block.title}</h4>
          <span className="ag-proposal-hint">
            Agent proposal: <b>{CHART_LABELS[proposed] ?? proposed}</b>
            {active !== proposed ? ` · Switched to ${CHART_LABELS[active] ?? active}` : ""}
          </span>
        </div>
        <div className="ag-chart-switcher" role="group" aria-label={`Visualization for ${block.title}`}>
          {allowed.map((id) => (
            <button
              key={id}
              type="button"
              className="ag-chip"
              aria-pressed={active === id}
              onClick={() => choose(id)}
            >
              {CHART_LABELS[id] ?? id}
            </button>
          ))}
        </div>
      </div>
      {active === "table" || !fig || !WIDGET_IDS.has(active) ? (
        <DataTableBlock title={block.title} rows={rows} />
      ) : (
        <WidgetChart type={active as WidgetChartType} figure={fig} />
      )}
    </div>
  );
}

function CalloutBlock({ block }: { block: UiBlock }) {
  const tone = String(block.data.tone ?? "info");
  return (
    <div className={`ag-ui-block ag-callout ag-callout-${tone}`} role={tone === "amber" ? "status" : undefined}>
      <div className="ag-ui-head"><h4>{block.title}</h4></div>
      <p className="ag-action-summary">{String(block.data.text ?? "")}</p>
    </div>
  );
}

function TimelineBlock({ block }: { block: UiBlock }) {
  const items = (block.data.items as { date: string; title: string; detail?: string }[]) ?? [];
  return (
    <div className="ag-ui-block">
      <div className="ag-ui-head"><h4>{block.title}</h4></div>
      <ol className="ag-timeline">
        {items.map((item, idx) => (
          <li key={`${item.date}-${idx}`}>
            <span className="mono ag-tl-date">{item.date}</span>
            <div>
              <strong>{item.title}</strong>
              {item.detail && <p className="ag-action-summary">{item.detail}</p>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function TabsBlock({ block }: { block: UiBlock }) {
  const tabs = (block.data.tabs as { label: string; content: string }[]) ?? [];
  const [idx, setIdx] = useState(0);
  if (!tabs.length) return null;
  const active = tabs[Math.min(idx, tabs.length - 1)];
  return (
    <div className="ag-ui-block">
      <div className="ag-ui-head">
        <h4>{block.title}</h4>
        <div className="ag-chart-switcher" role="tablist" aria-label={block.title}>
          {tabs.map((t, i) => (
            <button key={t.label} type="button" role="tab" className="ag-chip" aria-selected={i === idx} onClick={() => setIdx(i)}>
              {t.label}
            </button>
          ))}
        </div>
      </div>
      <p className="ag-action-summary">{active.content}</p>
    </div>
  );
}

function AccordionBlock({ block }: { block: UiBlock }) {
  const items = (block.data.items as { title: string; content: string }[]) ?? [];
  return (
    <div className="ag-ui-block">
      <div className="ag-ui-head"><h4>{block.title}</h4></div>
      <div className="ag-accordion">
        {items.map((item, idx) => (
          <details key={idx} className="ag-acc-item">
            <summary>{item.title}</summary>
            <p className="ag-action-summary">{item.content}</p>
          </details>
        ))}
      </div>
    </div>
  );
}

const FORMAT_HANDOFF: Record<string, { href: string; label: string }> = {
  rfp_answer: { href: "#/agent?mode=rfp", label: "Open RFP UI" },
  client_voice_report: { href: "#/agent?mode=reports", label: "Open Standard Reports" },
  voting_executive_summary: { href: "#/agent?mode=reports", label: "Open Standard Reports" },
  issuer_dossier: { href: "#/agent?mode=reports", label: "Open Standard Reports" },
  deck_storyline: { href: "#/agent?mode=presentation", label: "Open Presentation Builder" },
  executive_brief: { href: "#/agent?mode=presentation", label: "Build Slide Deck" },
};

/** Interactive bar showing the agent's proposed output format and letting the user switch to another format. */
export function OutputProposalBar({
  proposal,
  selectedFormat,
  onSelectFormat,
  onApplyFormat,
}: {
  proposal: OutputProposal;
  selectedFormat?: string;
  onSelectFormat?: (formatId: string) => void;
  onApplyFormat?: (formatId: string) => void;
}) {
  const [localFmt, setLocalFmt] = useState(proposal.selected_format);
  const current = selectedFormat ?? localFmt;
  const alternatives = proposal.alternatives ?? [];
  const deck = proposal.deck_preset;
  const handoff = FORMAT_HANDOFF[current];

  const handleChange = (next: string) => {
    setLocalFmt(next);
    onSelectFormat?.(next);
  };

  return (
    <div className="ag-proposal-bar" role="region" aria-label="Agent output format proposal">
      <div className="ag-proposal-meta">
        <span className="ag-proposal-pill">
          {proposal.format_locked ? "Selected format" : "Agent proposal"}: <strong>{proposal.format_label}</strong>
        </span>
        {proposal.disclosure_mode === "external" && <span className="ag-proposal-pill ag-pill-amber">External safe</span>}
        {deck && <span className="ag-proposal-hint">Deck: {deck.profile} (≤ {deck.max_slides} slides)</span>}
      </div>
      {alternatives.length > 0 && (
        <div className="ag-proposal-controls">
          <select
            aria-label="Switch output format"
            value={current}
            onChange={(e) => handleChange(e.target.value)}
          >
            {alternatives.map((alt) => (
              <option key={alt.id} value={alt.id}>
                {alt.label}{alt.recommended ? " (Recommended)" : ""}
              </option>
            ))}
          </select>
          {onApplyFormat && current !== proposal.selected_format && (
            <button type="button" className="secondary ag-btn" onClick={() => onApplyFormat(current)}>
              Re-format answer
            </button>
          )}
          {handoff && (
            <a className="ag-action-link" href={handoff.href}>
              {handoff.label}
            </a>
          )}
        </div>
      )}
    </div>
  );
}

/** 3-Tier Generative UI Renderer: OpenUI blocks, all 12 ARP Dashboard charts, Interactive Lenses, and MiniApp v2. */
export function UiBlockRenderer({
  blocks,
  proposal,
  selectedFormat,
  chartOverrides,
  onSelectFormat,
  onApplyFormat,
  onChartChange,
  onAsk,
  onPin,
}: {
  blocks: UiBlock[];
  proposal?: OutputProposal | null;
  selectedFormat?: string;
  chartOverrides?: Record<string, string>;
  onSelectFormat?: (formatId: string) => void;
  onApplyFormat?: (formatId: string) => void;
  onChartChange?: (blockId: string, chartType: string) => void;
  onAsk?: (question: string) => void;
  onPin?: (block: UiBlock) => void;
}) {
  if (!blocks.length && !proposal) return null;
  return (
    <div className="ag-ui-stack">
      {proposal && (
        <OutputProposalBar
          proposal={proposal}
          selectedFormat={selectedFormat}
          onSelectFormat={onSelectFormat}
          onApplyFormat={onApplyFormat}
        />
      )}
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
          {block.kind === "dashboard_chart" && (
            <DashboardChartBlock
              block={block}
              overrideType={chartOverrides?.[block.block_id]}
              onChartChange={onChartChange}
            />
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
          {block.kind === "callout" && <CalloutBlock block={block} />}
          {block.kind === "timeline" && <TimelineBlock block={block} />}
          {block.kind === "tabs" && <TabsBlock block={block} />}
          {block.kind === "accordion" && <AccordionBlock block={block} />}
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
