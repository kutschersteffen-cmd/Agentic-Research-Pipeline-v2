import "../../../styles/portfolios.css";
import { useContext, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { paletteStyle } from "../../../components/charts/palettes";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { PanelHideContext } from "../../../lib/contextPanel";
import type { S } from "../../../types";
import { useChartStyle } from "./chartStyle";
import { DashboardBar } from "./DashboardBar";
import { useOpenDashboard, useViewWidgets } from "./dashboards";
import { DetailsPanel } from "./DetailsPanel";
import { ExportPanel, type ExportChoice } from "./ExportPanel";
import { totals, type Group } from "./figures";
import { formatCount, formatIntensity, formatScore, formatShare, formatVolume } from "./format";
import { styleLabel } from "./labels";
import { rememberPortfolio } from "./lastPortfolio";
import { LoadingFigures } from "./LoadingFigures";
import { NO_HOLDINGS_ACCESS, lacksHoldingsAccess, portfoliosQuery, positionsQuery } from "./queries";
import { SaveDashboardPanel } from "./SaveDashboardPanel";
import { StylePanel } from "./StylePanel";
import { WidgetBoard, inExport } from "./WidgetBoard";
import { GROUPS, lower, titleOf, type PortfolioWidget } from "./widgets";

const VIEWS = [{ id: "overview", label: "Overview" }, { id: "allocation", label: "Sectors & regions" }] as const;
type View = (typeof VIEWS)[number]["id"];
const ALL = "all";
const addressOf = (portfolioId: string, view: View) => `#/portfolios/${encodeURIComponent(portfolioId)}/${view}`;

/** What the right panel shows; a widget's settings name the widget. */
type Panel = { kind: "style" | "save" | "details" } | { kind: "edit"; widget: string } | { kind: "export"; widget?: string };

/** `#/portfolios/<id>/<view>` (spec portfolios-workspace): the figures of one portfolio, or of `all` together. The open dashboard
 * and what is changed on it stay until the browser tab is reloaded. */
export function AnalyticsPage({ portfolioId, view: asked }: { portfolioId: string; view: string | undefined }) {
  const known = VIEWS.find((v) => v.id === asked)?.id;
  const view = known ?? "overview";
  useEffect(() => {
    if (!known) window.location.replace(addressOf(portfolioId, "overview"));
  }, [known, portfolioId]);
  useEffect(() => rememberPortfolio(portfolioId), [portfolioId]);

  const query = useQuery(positionsQuery(portfolioId));
  const portfolio = query.data;
  const [style, setStyle] = useChartStyle();
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const close = () => { setPanel(null); hidePanel(); };
  const [dashboard, setDashboard] = useOpenDashboard();
  const [allocation, setAllocation] = useViewWidgets("allocation");
  const widgets = view === "overview" ? dashboard.widgets : allocation;
  const setWidgets = view === "overview" ? (next: PortfolioWidget[]) => setDashboard({ ...dashboard, widgets: next, edited: true }) : setAllocation;

  const noAccess = lacksHoldingsAccess(query.error);
  return (
    <div className="page wb-page pf-page" style={paletteStyle(style.palette)}>
      <header><div className="page-bar"><h1>Portfolio Analytics</h1></div></header>
      {noAccess
        ? <p className="error-text" role="alert">{NO_HOLDINGS_ACCESS}</p>
        : <PortfolioHead portfolioId={portfolioId} portfolio={portfolio} view={view} onPanel={(kind) => setPanel({ kind })} />}
      {query.isPending && <LoadingFigures />}
      {query.isError && !noAccess && (
        <>
          <p className="error-text" role="alert">The figures could not be loaded.</p>
          <button type="button" onClick={() => void query.refetch()}>Try again</button>
        </>
      )}
      {portfolio?.positions.length === 0 && (
        <p>This portfolio has no holdings yet. <a className="button-link btn-primary" href="#/portfolios/load">Load holdings</a></p>
      )}
      {portfolio && portfolio.positions.length > 0 && (
        <>
          <KeyFigures figures={keyFigures(portfolio)} />
          <nav className="wb-tabs" aria-label="Views">
            {VIEWS.map((v) => <a key={v.id} href={addressOf(portfolioId, v.id)} aria-current={v.id === view ? "page" : undefined}>{v.label}</a>)}
          </nav>
          {view === "overview" && (
            <DashboardBar
              dashboard={dashboard}
              onOpen={(next) => { setDashboard(next); if (panel) close(); }}
              onSave={() => setPanel({ kind: "save" })}
              onAdded={(next, widget) => { setDashboard(next); setPanel({ kind: "edit", widget }); }}
            />
          )}
          {view === "allocation" && <GroupBy widgets={allocation} onChange={setAllocation} />}
          {widgets.length === 0 && <p className="muted">This dashboard is empty. Add the first widget. It starts as a chart.</p>}
          <WidgetBoard
            widgets={widgets}
            onChange={setWidgets}
            positions={portfolio.positions}
            values={style.values}
            editing={panel?.kind === "edit" ? panel.widget : null}
            onEdit={(widget) => (widget ? setPanel({ kind: "edit", widget }) : close())}
            onExport={(widget) => setPanel({ kind: "export", widget })}
            free={view === "overview"}
          />
          {portfolio.simulated && <p className="wg-note">ESG and climate values are simulated.</p>}
        </>
      )}
      {panel?.kind === "style" && <StylePanel style={style} onChange={setStyle} onClose={close} />}
      {panel?.kind === "save" && <SaveDashboardPanel dashboard={dashboard} onOpen={setDashboard} onClose={close} />}
      {panel?.kind === "details" && portfolio && <DetailsPanel key={portfolioId} portfolio={portfolio} onClose={close} />}
      {panel?.kind === "export" && portfolio && (
        <ExportPanel
          key={panel.widget}
          choices={exportChoices(portfolio, view === "overview" ? dashboard.name : labelOf(view), widgets, [...dashboard.widgets, ...allocation], panel.widget)}
          palette={style.palette}
          onClose={close}
        />
      )}
    </div>
  );
}

const labelOf = (view: View) => VIEWS.find((v) => v.id === view)!.label;

/** What can be exported: the widget whose `Export` was pressed, the open view, or every view. */
function exportChoices({ name, positions }: S["PortfolioPositions"], shownAs: string, shown: PortfolioWidget[], all: PortfolioWidget[], pressed?: string): ExportChoice[] {
  const file = (label: string, title: string, widgets: PortfolioWidget[]) => ({ label, title, widgets: () => widgets.map((w) => inExport(w, positions)) });
  const one = shown.find((w) => w.id === pressed);
  return [
    ...(one ? [file(`${titleOf(one)}, this widget`, titleOf(one), [one])] : []),
    ...(shown.length ? [file("The widgets of this view", `${name}, ${shownAs}`, shown)] : []),
    file("All views of this portfolio", name, all),
  ];
}

function keyFigures({ positions }: S["PortfolioPositions"]) {
  const t = totals(positions);
  return [
    { label: "Volume", value: formatVolume(t.market_value_eur) },
    { label: "Holdings", value: formatCount(t.holdings) },
    { label: "ESG score", value: formatScore(t.esg), unit: "of 10" },
    { label: "WACI", value: formatIntensity(t.waci), unit: "tCO2e/EUR m" },
    { label: "Financed emissions", value: formatCount(t.financed_emissions_tco2e), unit: "tCO2e" },
    { label: "Emissions coverage", value: formatShare(t.coverage) },
  ].map((figure) => (figure.value === "–" ? { ...figure, unit: undefined } : figure));
}

/** Which portfolio, what it is, and the buttons for the whole page. It stands while the figures load. */
function PortfolioHead({ portfolioId, portfolio, view, onPanel }: {
  portfolioId: string;
  portfolio: S["PortfolioPositions"] | undefined;
  view: View;
  onPanel: (kind: "style" | "export" | "details") => void;
}) {
  const names = useQuery(portfoliosQuery).data ?? [];
  return (
    <>
      <div className="pf-filters">
        <label className="pf-field pf-wide">Portfolio
          <select value={portfolioId} onChange={(e) => { window.location.hash = addressOf(e.target.value, view); }}>
            <option value={ALL}>All portfolios</option>
            {names.map((p) => <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option>)}
          </select>
        </label>
        <span className="pf-end wg-actions">
          <button type="button" className="wg-button" onClick={() => onPanel("style")}>Style</button>
          <button type="button" className="wg-button" disabled={!portfolio?.positions.length} onClick={() => onPanel("export")}>Export</button>
        </span>
      </div>
      <p className="pf-details">
        <span>{portfolio ? details(portfolio, names.length) : "\u00a0"}</span>
        {portfolio && portfolioId !== ALL && <button type="button" className="link-button" onClick={() => onPanel("details")}>Edit details</button>}
      </p>
    </>
  );
}

function details({ portfolio_id, legal_entity, style, as_of }: S["PortfolioPositions"], portfolios: number): string {
  const what = portfolio_id === ALL ? [`${portfolios} portfolios`] : [legal_entity ?? "–", styleLabel(style) ?? "–"];
  return [...what, as_of ? `holdings as of ${as_of}` : "no holdings"].join(" · ");
}

/** What the first widget of `Sectors & regions` groups by. */
function GroupBy({ widgets, onChange }: { widgets: PortfolioWidget[]; onChange: (widgets: PortfolioWidget[]) => void }) {
  const choices: Group[] = ["sector", "region", "country"];
  const pick = (group: Group) => onChange(widgets.map((w) => (w.id === "a" ? { ...w, group, split_by: null, title: `By ${lower(GROUPS[group].label)}` } : w)));
  return (
    <div className="pf-filters">
      <label className="pf-field">Group by
        <select value={widgets.find((w) => w.id === "a")!.group} onChange={(e) => pick(e.target.value as Group)}>
          {choices.map((group) => <option key={group} value={group}>{GROUPS[group].label}</option>)}
        </select>
      </label>
    </div>
  );
}
