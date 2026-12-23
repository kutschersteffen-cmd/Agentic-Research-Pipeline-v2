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
import { FigureTable, type Column } from "./FigureTable";
import { formatCount, formatIntensity, formatScore, formatTonnes, formatVolume } from "./format";
import { legalEntityOf, styleLabel, styleOf } from "./labels";
import {
  GROUPS, MEASURES, NO_FILTERS, SPLITS, filterValues, joined, listFigure, listRows, matching,
  type Filters, type GroupBy, type ListRow, type Portfolio,
} from "./listRows";
import { NO_HOLDINGS_ACCESS, lacksHoldingsAccess, portfoliosQuery, summaryQuery } from "./queries";

/** `#/portfolios` (spec portfolios-workspace): every portfolio with its legal entity, style and figures, as a table or a chart. */
export function PortfolioListPage() {
  const summary = useQuery(summaryQuery);
  return (
    <div className="page wb-page pf-page" style={paletteStyle("App")}>
      <header><div className="page-bar"><h1>Portfolios</h1></div></header>
      {summary.isPending && <p className="muted" role="status">Loading the figures…</p>}
      {summary.data?.length === 0 && <p>No portfolios yet. Load a holdings file to create the first one. <LoadHoldingsLink /></p>}
      {summary.data && summary.data.length > 0 && <PortfolioList portfolios={summary.data} />}
      {summary.isError && (lacksHoldingsAccess(summary.error) ? <NamesOnly /> : (
        <>
          <p className="error-text" role="alert">The figures could not be loaded.</p>
          <button type="button" onClick={() => void summary.refetch()}>Try again</button>
        </>
      ))}
    </div>
  );
}

const LoadHoldingsLink = () => <a className="button-link btn-primary" href="#/portfolios/load">Load holdings</a>;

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

const FIGURES: Column<ListRow>[] = [
  { label: "Volume", figure: true, text: (r) => formatVolume(r.market_value_eur) },
  { label: "Holdings", figure: true, text: (r) => formatCount(r.holdings) },
  { label: "ESG score", figure: true, text: (r) => formatScore(r.esg) },
  { label: "WACI", figure: true, text: (r) => formatIntensity(r.waci) },
  { label: "Financed emissions", figure: true, text: (r) => formatTonnes(r.financed_emissions_tco2e) },
];
const PORTFOLIO_COLUMNS: Column<ListRow>[] = [
  { label: "Legal entity", text: (r) => r.portfolios[0].legal_entity ?? "–" },
  { label: "Style", text: (r) => styleLabel(r.portfolios[0].style) ?? "–" },
  ...FIGURES,
  { label: "Data as of", text: (r) => r.portfolios[0].as_of ?? "–" },
];
const GROUP_COLUMNS: Column<ListRow>[] = [{ label: "Portfolios", figure: true, text: (r) => formatCount(r.portfolios.length) }, ...FIGURES];

const hrefOf = (row: ListRow) => `#/portfolios/${encodeURIComponent(row.key)}`;
/** `title` is there once the person has given one; until then the widget is named by what it shows. */
type ListSettings = Omit<WidgetSettings, "title"> & { title?: string };
const TABLE_FIRST: ListSettings = { show: "table", chart: "ranking", measure: MEASURES[0].id, splitBy: null };

function PortfolioList({ portfolios }: { portfolios: Portfolio[] }) {
  const [filters, setFilters] = useState(NO_FILTERS);
  const [groupBy, setGroupBy] = useState<GroupBy>("portfolio");
  const [settings, setSettings] = useState(TABLE_FIRST); // kept here, so that a search without a match does not lose them
  const [editing, setEditing] = useState(false);
  const shown = matching(portfolios, filters);
  return (
    <>
      <KeyFigures figures={keyFigures(shown)} />
      <div className="pf-filters">
        <ListFilters portfolios={portfolios} filters={filters} onChange={setFilters} />
        <label className="pf-field">Group by
          <select value={groupBy} onChange={(e) => setGroupBy(e.target.value as GroupBy)}>
            {Object.entries(GROUPS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        <LoadHoldingsLink />
      </div>
      {shown.length === 0
        ? <p className="muted" role="status">No portfolios match.</p>
        : <ListWidget portfolios={shown} groupBy={groupBy} settings={settings} onChange={(change) => setSettings((s) => ({ ...s, ...change }))} editing={editing} onEditing={setEditing} />}
    </>
  );
}

function keyFigures(portfolios: Portfolio[]) {
  const count = (test: (p: Portfolio) => boolean) => String(portfolios.filter(test).length);
  return [
    { label: "Portfolios", value: String(portfolios.length) },
    { label: "Volume", value: formatVolume(joined(portfolios).market_value_eur) },
    { label: "Active", value: count((p) => p.style === "active") },
    { label: "Passive", value: count((p) => p.style === "passive") },
    { label: "Legal entities", value: String(new Set(portfolios.flatMap((p) => p.legal_entity ?? [])).size) },
  ];
}

function ListFilters({ portfolios, filters, onChange }: { portfolios: Portfolio[]; filters: Filters; onChange: (filters: Filters) => void }) {
  const choice = (label: string, value: string, options: string[], change: (value: string) => void) => (
    <label className="pf-field">{label}
      <select value={value} onChange={(e) => change(e.target.value)}>
        <option value="">All</option>
        {options.map((option) => <option key={option}>{option}</option>)}
      </select>
    </label>
  );
  return (
    <>
      <label className="pf-field">Search
        <input type="search" placeholder="Portfolio name" value={filters.search} onChange={(e) => onChange({ ...filters, search: e.target.value })} />
      </label>
      {choice("Legal entity", filters.legalEntity, filterValues(portfolios, "legal_entity"), (legalEntity) => onChange({ ...filters, legalEntity }))}
      {choice("Style", filters.style, filterValues(portfolios, "style"), (style) => onChange({ ...filters, style }))}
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

function ListWidget({ portfolios, groupBy, settings, onChange, editing, onEditing }: {
  portfolios: Portfolio[];
  groupBy: GroupBy;
  settings: ListSettings;
  onChange: (change: Partial<ListSettings>) => void;
  editing: boolean;
  onEditing: (editing: boolean) => void;
}) {
  const byPortfolio = groupBy === "portfolio";
  const name = GROUPS[groupBy];
  const defaultTitle = byPortfolio ? "All portfolios" : `By ${name.toLowerCase()}`;
  const hidePanel = useContext(PanelHideContext);
  const stopEditing = () => { onEditing(false); hidePanel(); };
  const measure = measureOf(settings);
  const split = showsSplit(settings.chart) ? SPLITS.find((s) => s.id === settings.splitBy) ?? SPLITS[0] : null;
  const rows = listRows(portfolios, groupBy);
  const figure = listFigure(rows, measure, split?.id ?? null, byPortfolio ? (row) => { window.location.hash = hrefOf(row); } : undefined);
  const subtitle = settings.show === "table" ? `Key figures by ${name.toLowerCase()}`
    : settings.chart === "scatter" ? "ESG score against WACI"
      : `${measure.label} by ${name.toLowerCase()}${split ? ` and ${split.label.toLowerCase()}` : ""}`;
  return (
    <>
      <Widget
        title={settings.title || defaultTitle}
        subtitle={subtitle}
        show={settings.show}
        onShow={(show) => onChange({ show })}
        chart={settings.chart}
        figure={{ ...figure, title: subtitle }}
        values
        table={<FigureTable name={name} rows={rows} columns={byPortfolio ? PORTFOLIO_COLUMNS : GROUP_COLUMNS} hrefOf={byPortfolio ? hrefOf : undefined} />}
        editing={editing}
        onEdit={() => (editing ? stopEditing() : onEditing(true))}
        note={portfolios.some((p) => p.simulated) ? "ESG and climate values are simulated." : undefined}
      />
      {editing && (
        <SidePanel title="Edit widget" tab="Widget" onClose={stopEditing}>
          <EditWidgetPanel
            settings={{ ...settings, title: settings.title ?? defaultTitle, measure: measure.id }}
            onChange={onChange}
            offer={{ compared: 1, additive: true, splits: true, dots: true }}
            measures={measuresFor(settings)}
            splits={SPLITS}
            onDone={stopEditing}
          />
        </SidePanel>
      )}
    </>
  );
}
