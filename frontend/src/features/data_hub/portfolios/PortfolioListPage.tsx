import { HiddenRows } from "../../../components/ui/HiddenRows";
import { Select } from "../../../components/ui/Select";
import "../../../styles/portfolios.css";
import { useContext, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { paletteStyle } from "../../../components/charts/palettes";
import { EditWidgetPanel, type WidgetSettings } from "../../../components/charts/widget/EditWidgetPanel";
import { showsParts, showsSplit } from "../../../components/charts/widget/figure";
import { Widget } from "../../../components/charts/widget/Widget";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { PanelHideContext } from "../../../lib/contextPanel";
import { useChartStyle, type ChartStyle } from "./chartStyle";
import { ExportPanel } from "./ExportPanel";
import { FigureTable, inFile, type FileColumn } from "./FigureTable";
import { formatCount, formatIntensity, formatScore, formatTonnes, formatVolume } from "./format";
import { legalEntityOf, styleLabel, styleOf } from "./labels";
import {
  GROUPS, MEASURES, NO_FILTERS, SPLITS, filterValues, joined, listFigure, listRows, matching,
  type Filters, type GroupBy, type ListRow, type Portfolio,
} from "./listRows";
import { LoadingFigures } from "./LoadingFigures";
import { StylePanel } from "./StylePanel";
import { dayText } from "../release/format";
import { NO_HOLDINGS_ACCESS, lacksHoldingsAccess, portfoliosQuery, summaryQuery } from "./queries";
import { Icon } from "../../../components/Icon";
import { EmptyCard } from "../../../components/EmptyCard";
import { LoadError } from "../../../components/LoadError";

/** `#/portfolios` (spec portfolios-workspace): every portfolio with its legal entity, style and figures, as a table or a chart. */
export function PortfolioListPage() {
  const summary = useQuery(summaryQuery);
  const [style, setStyle] = useChartStyle();
  return (
    <div className="page wb-page pf-page" style={paletteStyle(style.palette)}>
      <header><div className="page-bar"><h1>Portfolios</h1></div></header>
      {summary.isPending && <LoadingFigures />}
      {summary.data?.length === 0 && <EmptyCard title="No portfolios yet." text="Load a holdings file to create the first one."><LoadHoldingsLink /></EmptyCard>}
      {summary.data && summary.data.length > 0 && <PortfolioList portfolios={summary.data} style={style} onStyle={setStyle} />}
      {summary.isError && (lacksHoldingsAccess(summary.error) ? <NamesOnly /> : <LoadError what="The figures" error={summary.error} />)}
    </div>
  );
}

const LoadHoldingsLink = () => <a className="button-link btn-primary" href="#/feeds/load/holdings"><Icon name="Upload" />Load holdings</a>;

/** What a user without holdings access sees: the names and labels, no figure (spec decision 8). */
function NamesOnly() {
  const portfolios = useQuery(portfoliosQuery).data ?? [];
  return (
    <>
      <p className="error-text" role="alert">{NO_HOLDINGS_ACCESS}</p>
      <FigureTable
        name="Portfolio"
        rows={portfolios.map((p) => ({ key: p.portfolio_id, label: p.name, entity: legalEntityOf(p), style: styleLabel(styleOf(p)) }))}
        columns={[{ label: "Legal entity", text: (p) => p.entity ?? "–" }, { label: "Style", text: (p) => p.style ?? "–" }]}
      />
    </>
  );
}

const figure = (label: string, fileLabel: string, format: (value: number | null) => string, value: (row: ListRow) => number | null): FileColumn<ListRow> =>
  ({ label, fileLabel, figure: true, text: (row) => format(value(row)), value });
const text = (label: string, value: (row: ListRow) => string | null): FileColumn<ListRow> =>
  ({ label, fileLabel: label, text: (row) => value(row) ?? "–", value });

const FIGURES = [
  figure("Volume", "Volume (EUR)", formatVolume, (r) => r.market_value_eur),
  figure("Holdings", "Holdings", formatCount, (r) => r.holdings),
  figure("ESG score", "ESG score", formatScore, (r) => r.esg),
  figure("WACI", "WACI (tCO2e/EUR m)", formatIntensity, (r) => r.waci),
  figure("Financed emissions", "Financed emissions (tCO2e)", formatTonnes, (r) => r.financed_emissions_tco2e),
];
const PORTFOLIO_COLUMNS = [
  text("Legal entity", (r) => r.portfolios[0].legal_entity),
  text("Style", (r) => styleLabel(r.portfolios[0].style)),
  ...FIGURES,
  { ...text("Data as of", (r) => r.portfolios[0].as_of), text: (r: ListRow) => (r.portfolios[0].as_of ? dayText(r.portfolios[0].as_of) : "–") },
];
const GROUP_COLUMNS = [figure("Portfolios", "Portfolios", formatCount, (r) => r.portfolios.length), ...FIGURES];

const hrefOf = (row: ListRow) => `#/portfolios/${encodeURIComponent(row.key)}/overview`;
/** `title` is there once the person has given one; until then the widget is named by what it shows. */
type ListSettings = Omit<WidgetSettings, "title"> & { title?: string };
const TABLE_FIRST: ListSettings = { show: "table", chart: "ranking", measure: MEASURES[0].id, splitBy: null };

/** What the right panel shows. */
type Panel = "style" | "edit" | "export";

function PortfolioList({ portfolios, style, onStyle }: { portfolios: Portfolio[]; style: ChartStyle; onStyle: (style: ChartStyle) => void }) {
  const [filters, setFilters] = useState(NO_FILTERS);
  const [groupBy, setGroupBy] = useState<GroupBy>("portfolio");
  const [settings, setSettings] = useState(TABLE_FIRST); // kept here, so that a search without a match does not lose them
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const close = () => { setPanel(null); hidePanel(); };
  const shown = matching(portfolios, filters);
  return (
    <>
      <KeyFigures figures={keyFigures(shown)} />
      <div className="pf-filters">
        <ListFilters portfolios={portfolios} filters={filters} onChange={setFilters} />
        <label className="pf-field">Group by
          <Select value={groupBy} options={Object.entries(GROUPS).map(([id, label]) => ({ value: id as GroupBy, label }))} onChange={setGroupBy} />
        </label>
        <button type="button" className="wg-button pf-end" onClick={() => setPanel("style")}>Style</button>
        <LoadHoldingsLink />
      </div>
      {shown.length === 0
        ? <p className="muted" role="status">No portfolios match.</p>
        : (
          <ListWidget
            portfolios={shown}
            groupBy={groupBy}
            settings={settings}
            onChange={(change) => setSettings((s) => ({ ...s, ...change }))}
            style={style}
            panel={panel}
            onPanel={(next) => (next ? setPanel(next) : close())}
          />
        )}
      <HiddenRows hidden={portfolios.length - shown.length} unit={["portfolio is", "portfolios are"]} onShowAll={() => setFilters(NO_FILTERS)} />
      {panel === "style" && <StylePanel style={style} onChange={onStyle} onClose={close} />}
    </>
  );
}

function keyFigures(portfolios: Portfolio[]) {
  const entities = new Set(portfolios.flatMap((p) => p.legal_entity ?? []));
  const count = (test: (p: Portfolio) => boolean) => String(portfolios.filter(test).length);
  return [
    { label: "Portfolios", value: String(portfolios.length) },
    { label: "Volume", value: formatVolume(joined(portfolios).market_value_eur) },
    ...(portfolios.some((p) => p.style) ? [{ label: "Active", value: count((p) => p.style === "active") }, { label: "Passive", value: count((p) => p.style === "passive") }] : []),
    ...(entities.size ? [{ label: "Legal entities", value: String(entities.size) }] : []),
  ];
}

function ListFilters({ portfolios, filters, onChange }: { portfolios: Portfolio[]; filters: Filters; onChange: (filters: Filters) => void }) {
  const choice = (label: string, value: string, options: string[], change: (value: string) => void) => (
    <label className="pf-field">{label}
      <Select value={value} options={[{ value: "", label: "All" }, ...options.map((option) => ({ value: option, label: option }))]} onChange={change} />
    </label>
  );
  return (
    <>
      <label className="pf-field">Search
        <input type="search" placeholder="Name" value={filters.search} onChange={(e) => onChange({ ...filters, search: e.target.value })} />
      </label>
      {portfolios.some((p) => p.legal_entity) && choice("Legal entity", filters.legalEntity, filterValues(portfolios, "legal_entity"), (legalEntity) => onChange({ ...filters, legalEntity }))}
      {portfolios.some((p) => p.style) && choice("Style", filters.style, filterValues(portfolios, "style"), (style) => onChange({ ...filters, style }))}
    </>
  );
}

/** The measures a chart type can draw: parts of a whole need one that adds up, and only the volume comes split. */
function measuresFor({ show, chart }: ListSettings) {
  if (show === "table") return MEASURES;
  if (showsSplit(chart)) return MEASURES.slice(0, 1);
  return showsParts(chart) ? MEASURES.filter((m) => m.additive) : MEASURES;
}

function measureOf(settings: ListSettings) {
  const measures = measuresFor(settings);
  return measures.find((m) => m.id === settings.measure) ?? measures[0];
}

function ListWidget({ portfolios, groupBy, settings, onChange, style, panel, onPanel }: {
  portfolios: Portfolio[];
  groupBy: GroupBy;
  settings: ListSettings;
  onChange: (change: Partial<ListSettings>) => void;
  style: ChartStyle;
  panel: Panel | null;
  onPanel: (panel: Panel | null) => void;
}) {
  const byPortfolio = groupBy === "portfolio";
  const name = GROUPS[groupBy];
  const defaultTitle = byPortfolio ? "All portfolios" : `By ${name.toLowerCase()}`;
  const title = settings.title || defaultTitle;
  const editing = panel === "edit";
  const close = () => onPanel(null);
  const measure = measureOf(settings);
  const split = showsSplit(settings.chart) ? SPLITS.find((s) => s.id === settings.splitBy) ?? SPLITS[0] : null;
  const rows = listRows(portfolios, groupBy);
  const drawn = listFigure(rows, measure, split?.id ?? null, byPortfolio ? (row) => { window.location.hash = hrefOf(row); } : undefined);
  const columns = byPortfolio ? PORTFOLIO_COLUMNS.filter((c) => c.figure || rows.some((r) => c.value(r))) : GROUP_COLUMNS; // a label nobody set has no column
  const subtitle = settings.show === "table" ? `Key figures by ${name.toLowerCase()}`
    : settings.chart === "scatter" ? "ESG score against WACI"
      : `${measure.label} by ${name.toLowerCase()}${split ? ` and ${split.label.toLowerCase()}` : ""}`;
  const figure = { ...drawn, title: subtitle };
  const inExport = () => [{ title, subtitle, ...inFile(name, rows, columns), chart: settings.chart, figure }];
  return (
    <>
      <Widget
        title={title}
        subtitle={subtitle}
        show={settings.show}
        onShow={(show) => onChange({ show })}
        chart={settings.chart}
        figure={figure}
        values={style.values}
        table={<FigureTable name={name} rows={rows} columns={columns} hrefOf={byPortfolio ? hrefOf : undefined} />}
        editing={editing}
        onEdit={() => onPanel(editing ? null : "edit")}
        onExport={() => onPanel("export")}
        note={portfolios.some((p) => p.simulated) ? "ESG and climate values are simulated." : undefined}
      />
      {editing && (
        <SidePanel title="Edit widget" tab="Widget" onClose={close}>
          <EditWidgetPanel
            settings={{ ...settings, title: settings.title ?? defaultTitle, measure: measure.id }}
            onChange={onChange}
            offer={{ compared: 1, additive: true, splits: true, dots: true }}
            measures={measuresFor(settings)}
            splits={SPLITS}
            onDone={close}
          />
        </SidePanel>
      )}
      {panel === "export" && <ExportPanel choices={[{ label: `${title}, this widget`, title, widgets: inExport }]} palette={style.palette} onClose={close} />}
    </>
  );
}
