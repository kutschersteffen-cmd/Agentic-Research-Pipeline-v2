import "../../../styles/portfolios.css";
import { useCallback, useContext, useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { paletteStyle } from "../../../components/charts/palettes";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { PanelHideContext } from "../../../lib/contextPanel";
import type { S } from "../../../types";
import { ALL, AnalyticsHead, addressOf } from "./AnalyticsHead";
import { useChartStyle } from "./chartStyle";
import { ColumnsPanel } from "./ColumnsPanel";
import { CompanyPanel } from "./CompanyPanel";
import { ComparedFigures, DifferenceMap, differenceInExport } from "./Compared";
import { DashboardBar } from "./DashboardBar";
import { useOpenDashboard, useViewWidgets } from "./dashboards";
import { DetailsPanel } from "./DetailsPanel";
import { ExportPanel, type ExportChoice } from "./ExportPanel";
import { totals, type Group } from "./figures";
import { formatCount, formatIntensity, formatScore, formatShare, formatVolume } from "./format";
import { ALL_HOLDINGS, type Holdings } from "./holdings";
import { HoldingsView, holdingsInExport, holdingsShown, sendable } from "./HoldingsView";
import { rememberPortfolio } from "./lastPortfolio";
import { LoadingFigures } from "./LoadingFigures";
import { NO_HOLDINGS_ACCESS, lacksHoldingsAccess, portfoliosQuery, positionsQuery } from "./queries";
import { SaveDashboardPanel } from "./SaveDashboardPanel";
import { SendPanel, type SendUniverse } from "./SendPanel";
import { StylePanel } from "./StylePanel";
import { WidgetBoard, inExport } from "./WidgetBoard";
import { GROUPS, lower, type OpenRow, type PortfolioWidget, type Side } from "./widgets";

const VIEWS = [{ id: "overview", label: "Overview" }, { id: "holdings", label: "Holdings" }, { id: "allocation", label: "Sectors & regions" }] as const;
type View = (typeof VIEWS)[number]["id"];

/** What the right panel shows. `widget` is the id of a widget, on the Holdings view `h`. */
type Panel =
  | { kind: "style" | "save" | "details" | "columns" | "send" }
  | { kind: "edit"; widget: string }
  | { kind: "export"; widget?: string }
  | { kind: "company"; key: string };

/** `#/portfolios/<id>/<view>?compare=<id>` (spec portfolios-workspace): the figures of one portfolio, or of `all` together, alone or
 * beside a second one. The open dashboard and what is changed on it stay until the browser tab is reloaded, the filters while the
 * person looks at another portfolio or view. */
export function AnalyticsPage({ portfolioId, view: asked, compare: wanted, onSendUniverse }: {
  portfolioId: string;
  view: string | undefined;
  compare: string | null;
  onSendUniverse: SendUniverse;
}) {
  const known = VIEWS.find((v) => v.id === asked)?.id;
  const view = known ?? "overview";
  const compare = wanted === portfolioId ? null : wanted;
  const shown = { portfolioId, view, compare };
  useEffect(() => {
    if (!known) window.location.replace(addressOf({ portfolioId, view: "overview", compare }));
  }, [known, portfolioId, compare]);
  useEffect(() => rememberPortfolio(portfolioId), [portfolioId]);

  const query = useQuery(positionsQuery(portfolioId));
  const portfolio = query.data;
  // While another second portfolio loads, the former one stays, dimmed, so that nothing moves.
  const second = useQuery({ ...positionsQuery(compare ?? ""), enabled: compare !== null, placeholderData: keepPreviousData });
  const compared = compare !== null && second.data?.positions.length ? second.data : undefined;
  const sides = useMemo<Side[]>(() => [portfolio, compared].flatMap((p) => p ?? []), [portfolio, compared]);

  const [style, setStyle] = useChartStyle();
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const close = () => { setPanel(null); hidePanel(); };
  const edit = (widget: string | null) => (widget ? setPanel({ kind: "edit", widget }) : close());
  const [dashboard, setDashboard] = useOpenDashboard();
  const [allocation, setAllocation] = useViewWidgets("allocation");
  const [holdings, setHoldings] = useState(ALL_HOLDINGS);

  const openRow = useCallback<OpenRow>((group, row) => {
    if (group === "company") return setPanel({ kind: "company", key: row.key });
    setHoldings((h) => ({ ...ALL_HOLDINGS, columns: h.columns, [group]: row.label }));
    window.location.hash = addressOf({ portfolioId, view: "holdings", compare });
  }, [portfolioId, compare]);
  const board = {
    sides,
    values: style.values,
    editing: panel?.kind === "edit" ? panel.widget : null,
    onEdit: edit,
    onExport: (widget: string) => setPanel({ kind: "export", widget }),
    onOpen: openRow,
  };

  const noAccess = lacksHoldingsAccess(query.error);
  return (
    <div className={compared && second.isPlaceholderData ? "page wb-page pf-page pf-stale" : "page wb-page pf-page"} aria-busy={second.isFetching && second.isPlaceholderData} style={paletteStyle(style.palette)}>
      <header><div className="page-bar"><h1>Portfolio Analytics</h1></div></header>
      {noAccess
        ? <p className="error-text" role="alert">{NO_HOLDINGS_ACCESS}</p>
        : <AnalyticsHead shown={shown} portfolio={portfolio} compared={compared} onPanel={(kind) => setPanel({ kind })} />}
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
          {compare && !compared && <NoComparison id={compare} alone={portfolio.name} failed={second.isError} loading={second.isFetching} onRetry={() => void second.refetch()} />}
          {compared ? <ComparedFigures sides={sides} /> : <KeyFigures figures={keyFigures(portfolio)} />}
          <nav className="wb-tabs" aria-label="Views">
            {VIEWS.map((v) => <a key={v.id} href={addressOf({ ...shown, view: v.id })} aria-current={v.id === view ? "page" : undefined}>{v.label}</a>)}
          </nav>
          {view === "overview" && (
            <>
              <DashboardBar
                dashboard={dashboard}
                onOpen={(next) => { setDashboard(next); if (panel) close(); }}
                onSave={() => setPanel({ kind: "save" })}
                onAdded={(next, widget) => { setDashboard(next); edit(widget); }}
              />
              {dashboard.widgets.length === 0 && <p className="muted">This dashboard is empty. Add the first widget. It starts as a chart.</p>}
              <WidgetBoard {...board} widgets={dashboard.widgets} onChange={(widgets) => setDashboard({ ...dashboard, widgets, edited: true })} free />
            </>
          )}
          {view === "holdings" && (
            <HoldingsView
              {...board}
              holdings={holdings}
              onChange={setHoldings}
              editing={board.editing === "h"}
              onEdit={(open) => edit(open ? "h" : null)}
              onExport={() => board.onExport("h")}
              onColumns={() => setPanel({ kind: "columns" })}
              onSend={() => setPanel({ kind: "send" })}
            />
          )}
          {view === "allocation" && (
            <>
              <GroupBy widgets={allocation} onChange={setAllocation} />
              <WidgetBoard
                {...board}
                widgets={allocation}
                onChange={setAllocation}
                drawn={(widget, grip) => (isDifference(widget, sides) ? <DifferenceMap sides={sides} grip={grip} onExport={() => board.onExport(widget.id)} /> : null)}
              />
            </>
          )}
          {simulated(portfolio, compared) && <p className="wg-note">ESG and climate values are simulated.</p>}
        </>
      )}
      {panel?.kind === "style" && <StylePanel style={style} onChange={setStyle} onClose={close} />}
      {panel?.kind === "save" && <SaveDashboardPanel dashboard={dashboard} onOpen={setDashboard} onClose={close} />}
      {panel?.kind === "details" && portfolio && <DetailsPanel key={portfolioId} portfolio={portfolio} onClose={close} />}
      {panel?.kind === "company" && portfolio && <CompanyPanel companyKey={panel.key} sides={sides} simulated={simulated(portfolio, compared)} onClose={close} />}
      {panel?.kind === "columns" && <ColumnsPanel columns={holdings.columns} onChange={(columns) => setHoldings({ ...holdings, columns })} onClose={close} />}
      {panel?.kind === "send" && portfolio && (
        <SendPanel companyIds={sendable(holdingsShown(sides, holdings).rows)} name={universeName(portfolio.name, holdings)} onSendUniverse={onSendUniverse} onClose={close} />
      )}
      {panel?.kind === "export" && portfolio && (
        <ExportPanel
          key={panel.widget}
          choices={exportChoices(sides, view === "overview" ? dashboard.name : VIEWS.find((v) => v.id === view)!.label, view, { overview: dashboard.widgets, allocation }, holdings, panel.widget)}
          palette={style.palette}
          onClose={close}
        />
      )}
    </div>
  );
}

const simulated = (...portfolios: (S["PortfolioPositions"] | undefined)[]) => portfolios.some((p) => p?.simulated);

/** With two portfolios the second widget of `Sectors & regions` shows where they differ. */
const isDifference = (widget: PortfolioWidget, sides: Side[]) => widget.id === "a2" && sides.length > 1;

const universeName = (portfolio: string, { sector, region, country }: Holdings) => [portfolio, sector, region, country].filter(Boolean).join(", ");

/** What can be exported: the widget whose `Export` was pressed, the open view, or every view. */
function exportChoices(sides: Side[], shownAs: string, view: View, boards: Record<Exclude<View, "holdings">, PortfolioWidget[]>, holdings: Holdings, pressed?: string): ExportChoice[] {
  const name = sides.map((side) => side.name).join(" and ");
  const exported = (w: PortfolioWidget) => (isDifference(w, sides) ? differenceInExport(sides) : inExport(w, sides));
  const widgetsOf = (v: View) => (v === "holdings" ? [holdingsInExport(sides, holdings)] : boards[v].map(exported));
  const own = view === "holdings" ? undefined : boards[view].find((w) => w.id === pressed);
  const one = own ? exported(own) : pressed === "h" ? holdingsInExport(sides, holdings) : null;
  return [
    ...(one ? [{ label: `${one.title}, this widget`, title: one.title, widgets: () => [one] }] : []),
    ...(view === "holdings" || boards[view].length ? [{ label: "The widgets of this view", title: `${name}, ${shownAs}`, widgets: () => widgetsOf(view) }] : []),
    { label: sides.length > 1 ? "All views of both portfolios" : "All views of this portfolio", title: name, widgets: () => VIEWS.flatMap((v) => widgetsOf(v.id)) },
  ];
}

/** Why the page shows the first portfolio alone although a second one is chosen. */
function NoComparison({ id, alone, failed, loading, onRetry }: { id: string; alone: string; failed: boolean; loading: boolean; onRetry: () => void }) {
  const names = useQuery(portfoliosQuery).data ?? [];
  const name = id === ALL ? "All portfolios" : names.find((p) => p.portfolio_id === id)?.name ?? id;
  if (loading) return <p className="muted" role="status">{`Loading ${name}…`}</p>;
  if (!failed) return <p className="muted" role="status">{`${name} has no holdings yet, so there is nothing to compare. Load its holdings or pick another portfolio.`}</p>;
  return (
    <>
      <p className="error-text" role="alert">{`The comparison with ${name} could not be loaded. You see ${alone} alone.`}</p>
      <button type="button" onClick={onRetry}>Try again</button>
    </>
  );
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
