import "../../../styles/portfolios.css";
import { useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useOpenTabInSight } from "../../../lib/useOpenTabInSight";
import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import { useAddressText, useAskedInAddress } from "../../../lib/useAddressSearch";
import { paletteStyle } from "../../../components/charts/palettes";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { PanelHideContext } from "../../../lib/contextPanel";
import type { S } from "../../../types";
import { AlertPanel } from "./AlertPanel";
import { AllocationView } from "./AllocationView";
import { ALL, AnalyticsHead, addressOf, type Shown } from "./AnalyticsHead";
import { ArgusDatasets } from "./ArgusDatasets";
import { AskPanel } from "./AskPanel";
import { useChartStyle } from "./chartStyle";
import { ColumnsPanel } from "./ColumnsPanel";
import { CompanyPanel } from "./CompanyPanel";
import { ComparedFigures, differenceInExport, isDifference } from "./Compared";
import { DashboardBar } from "./DashboardBar";
import { useOpenDashboard, useViewWidgets, type ViewWidgets } from "./dashboards";
import { DetailsPanel } from "./DetailsPanel";
import { EmissionsView, joinedHistories } from "./EmissionsView";
import { EngagementView } from "./EngagementView";
import { activeRules, fromSet, useExclusions, withRule } from "./exclusions";
import { ExclusionsView } from "./ExclusionsView";
import { ExportPanel, type ExportChoice } from "./ExportPanel";
import { simulate, totals, withScope3 } from "./figures";
import { formatCount, formatIntensity, formatScore, formatShare, formatVolume } from "./format";
import { esgNote, withCompanies } from "./gaps";
import { ALL_HOLDINGS, FIRST_ROWS, type Holdings } from "./holdings";
import { HoldingsView, holdingsInExport, holdingsShown, sendable } from "./HoldingsView";
import { rememberPortfolio } from "./lastPortfolio";
import { LoadingFigures } from "./LoadingFigures";
import { NO_HOLDINGS_ACCESS, emissionsHistoryQuery, engagementQuery, lacksHoldingsAccess, portfoliosQuery, positionsQuery } from "./queries";
import { RuleSetPanel } from "./RuleSetPanel";
import { SaveDashboardPanel } from "./SaveDashboardPanel";
import { SendPanel, type SendUniverse } from "../../../components/SendPanel";
import { StylePanel } from "./StylePanel";
import { useAlerts } from "./useAlerts";
import { ownContentOf } from "./viewWidgets";
import { VIEWS } from "./views";
import { WidgetBoard, inExport, type OwnContent } from "./WidgetBoard";
import type { OpenRow, PortfolioWidget, Side } from "./widgets";
import { Icon, PageIcon } from "../../../components/Icon";
import { EmptyCard } from "../../../components/EmptyCard";
import { LoadError } from "../../../components/LoadError";

type View = (typeof VIEWS)[number]["id"];

/** What the right panel shows. `widget` is the id of a widget, on the Holdings view `h`. */
type Panel =
  | { kind: "style" | "save" | "details" | "columns" | "send" | "rules" | "ask" }
  | { kind: "edit"; widget: string }
  | { kind: "export"; widget?: string }
  | { kind: "company" | "alert"; key: string };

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
  const [scope3, setScope3] = useState(false);
  const portfolio = useMemo(() => inScopes(query.data, scope3), [query.data, scope3]);
  // While another second portfolio loads, the former one stays, dimmed, so that nothing moves.
  const second = useQuery({ ...positionsQuery(compare ?? ""), enabled: compare !== null, placeholderData: keepPreviousData });
  const comparing = second.isFetching && second.isPlaceholderData;
  const compared = useMemo(() => (compare !== null && second.data?.positions.length ? inScopes(second.data, scope3) : undefined), [compare, second.data, scope3]);
  const sides = useMemo<Side[]>(() => [portfolio, compared].flatMap((p) => p ?? []), [portfolio, compared]);

  const [style, setStyle] = useChartStyle();
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const close = () => { setPanel(null); hidePanel(); };
  const edit = (widget: string | null) => (widget ? setPanel({ kind: "edit", widget }) : close());
  const [dashboard, setDashboard] = useOpenDashboard();
  const [widgets, setWidgets] = useViewWidgets(compared !== undefined);
  const asking = useAskedInAddress();
  const [holdings, setHoldings] = useState(() => ({ ...ALL_HOLDINGS, search: asking }));
  // The search of the Holdings view stands in the address as `q`; another view or another portfolio is opened without it, and its field is empty.
  useAddressText(holdings.search, (search) => setHoldings((h) => ({ ...h, search, shown: FIRST_ROWS })), view === "holdings");

  const openRow = useCallback<OpenRow>((group, row) => {
    if (group === "company") return setPanel({ kind: "company", key: row.key });
    setHoldings((h) => ({ ...ALL_HOLDINGS, columns: h.columns, [group]: row.label }));
    window.location.hash = addressOf({ portfolioId, view: "holdings", compare });
  }, [portfolioId, compare]);

  const [exclusions, setExclusions] = useExclusions();
  const simulation = useMemo(() => {
    const rules = activeRules(exclusions);
    return { rules, ...simulate(sides[0]?.positions ?? [], rules, exclusions.redistribute) };
  }, [sides, exclusions]);
  const exclude = (company: string) => {
    setExclusions(withRule(exclusions, { criterion: "company", value: company }));
    window.location.hash = addressOf({ portfolioId, view: "exclusions", compare });
  };

  const history = useQueries({
    queries: [portfolioId, ...(compared ? [compared.portfolio_id] : [])].map((id) => ({ ...emissionsHistoryQuery(id), enabled: view === "emissions" || panel?.kind === "export" })),
    combine: joinedHistories,
  });
  const own = useMemo(() => ownContentOf(sides, history.data, simulation), [sides, history.data, simulation]);
  const board = {
    sides,
    own,
    values: style.values,
    editing: panel?.kind === "edit" ? panel.widget : null,
    onEdit: edit,
    onExport: (widget: string) => setPanel({ kind: "export", widget }),
    onOpen: openRow,
  };

  // The alerts and the engagement figures take a second or two, so they are read before a person opens their view.
  const ready = portfolio !== undefined;
  const alerts = useAlerts(ready);
  useQueries({ queries: [portfolioId, ...(compare === null ? [] : [compare])].map((id) => ({ ...engagementQuery(id), enabled: ready })) });
  const alert = panel?.kind === "alert" ? alerts.rows.find((row) => row.key === panel.key) : undefined;

  const noAccess = lacksHoldingsAccess(query.error);
  const simulatedNote = simulated(portfolio, compared) && <p className="wg-note">ESG and climate values are simulated.</p>;
  return (
    <div className={compared && second.isPlaceholderData ? "page wb-page pf-page pf-stale" : "page wb-page pf-page"} aria-busy={comparing} style={paletteStyle(style.palette)}>
      <header><div className="page-bar"><h1>Portfolio Analytics</h1></div></header>
      {noAccess
        ? <p className="error-text" role="alert">{NO_HOLDINGS_ACCESS}</p>
        : <AnalyticsHead shown={shown} portfolio={portfolio} compared={compared} comparing={comparing} onPanel={(kind) => setPanel({ kind })} />}
      {query.isPending && <LoadingFigures />}
      {query.isError && !noAccess && <LoadError what="The figures" error={query.error} />}
      {portfolio?.positions.length === 0 && (
        <EmptyCard title="This portfolio has no holdings yet."><a className="button-link btn-primary" href="#/feeds/load/holdings"><Icon name="Upload" />Load holdings</a></EmptyCard>
      )}
      {portfolio && portfolio.positions.length > 0 && (
        <>
          {compare && !compared && <NoComparison id={compare} alone={portfolio.name} failed={second.isError} loading={second.isFetching} onRetry={() => void second.refetch()} />}
          {compared ? <ComparedFigures sides={sides} /> : <KeyFigures figures={keyFigures(portfolio)} />}
          {(compared ? sides.map((side) => esgNote(side.positions, side.name)) : [esgNote(portfolio.positions)]).map((note) => note && <p key={note} className="muted">{note}</p>)}
          <ViewTabs shown={shown} />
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
          {view === "allocation" && <AllocationView board={board} widgets={widgets.allocation} onChange={(next) => setWidgets("allocation", next)} />}
          {view === "esg" && <WidgetBoard {...board} widgets={widgets.esg} onChange={(next) => setWidgets("esg", next)} />}
          {view === "esg" && portfolioId !== ALL && <ArgusDatasets portfolio={portfolio} />}
          {view === "emissions" && (
            <EmissionsView board={board} widgets={widgets.emissions} onChange={(next) => setWidgets("emissions", next)} scope3={scope3} onScope3={setScope3} history={history} />
          )}
          {view === "exclusions" && (
            <ExclusionsView sides={sides} simulation={simulation} inUse={exclusions} onChange={setExclusions} onSave={() => setPanel({ kind: "rules" })}>
              <WidgetBoard {...board} widgets={widgets.exclusions} onChange={(next) => setWidgets("exclusions", next)} />
            </ExclusionsView>
          )}
          {view === "engagement" && <EngagementView portfolios={[portfolio, ...(compared ? [compared] : [])]} alerts={alerts} onOpen={(key) => setPanel({ kind: "alert", key })} note={simulatedNote} />}
          {scope3 && <p className="wg-note">Financed emissions include Scope 3, except over time.</p>}
          {view !== "engagement" && simulatedNote}
        </>
      )}
      {panel?.kind === "style" && <StylePanel style={style} onChange={setStyle} onClose={close} />}
      {panel?.kind === "save" && <SaveDashboardPanel dashboard={dashboard} onOpen={setDashboard} onClose={close} />}
      {panel?.kind === "details" && portfolio && <DetailsPanel key={portfolioId} portfolio={portfolio} onClose={close} />}
      {panel?.kind === "company" && portfolio && <CompanyPanel companyKey={panel.key} sides={sides} onExclude={() => exclude(panel.key)} onClose={close} />}
      {alert && <AlertPanel key={alert.key} row={alert} condition={alerts.conditionOf(alert.alert.rule_id)} onClose={close} />}
      {panel?.kind === "ask" && portfolio && <AskPanel key={portfolioId} portfolio={portfolio} onClose={close} />}
      {panel?.kind === "rules" && portfolio && (
        <RuleSetPanel
          inUse={exclusions}
          positions={portfolio.positions}
          onSaved={(name) => setExclusions(fromSet({ name, rules: simulation.rules, redistribute: exclusions.redistribute }))}
          onClose={close}
        />
      )}
      {panel?.kind === "columns" && <ColumnsPanel columns={holdings.columns} onChange={(columns) => setHoldings({ ...holdings, columns })} onClose={close} />}
      {panel?.kind === "send" && portfolio && (
        <SendPanel companyIds={sendable(holdingsShown(sides, holdings).rows)} name={universeName(portfolio.name, holdings)} onSendUniverse={onSendUniverse} onClose={close} />
      )}
      {panel?.kind === "export" && portfolio && (
        <ExportPanel
          key={panel.widget}
          choices={exportChoices(sides, view === "overview" ? dashboard.name : VIEWS.find((v) => v.id === view)!.label, view, { ...widgets, overview: dashboard.widgets, holdings: [], engagement: [] }, holdings, own, panel.widget)}
          palette={style.palette}
          onClose={close}
        />
      )}
    </div>
  );
}

const inScopes = <P extends S["PortfolioPositions"]>(portfolio: P | undefined, scope3: boolean) =>
  (portfolio && scope3 ? { ...portfolio, positions: withScope3(portfolio.positions) } : portfolio);

const simulated = (...portfolios: (S["PortfolioPositions"] | undefined)[]) => portfolios.some((p) => p?.simulated);

const universeName = (portfolio: string, { sector, region, country }: Holdings) => [portfolio, sector, region, country].filter(Boolean).join(", ");

/** What can be exported: the widget whose `Export` was pressed, the open view, or every view. */
function exportChoices(sides: Side[], shownAs: string, view: View, boards: ViewWidgets & Record<"overview" | "holdings" | "engagement", PortfolioWidget[]>, holdings: Holdings, ownContent: OwnContent, pressed?: string): ExportChoice[] {
  const name = sides.map((side) => side.name).join(" and ");
  const exported = (w: PortfolioWidget) => (isDifference(w, sides) ? differenceInExport(sides) : inExport(w, sides, ownContent));
  const widgetsOf = (v: View) => (v === "holdings" ? [holdingsInExport(sides, holdings)] : boards[v].map(exported).filter((w) => w.rows.length > 0));
  const own = boards[view].find((w) => w.id === pressed);
  const one = own ? exported(own) : pressed === "h" ? holdingsInExport(sides, holdings) : null;
  return [
    ...(one ? [{ label: `${one.title}, this widget`, title: one.title, widgets: () => [one] }] : []),
    ...(view === "holdings" || boards[view].length ? [{ label: "The widgets of this view", title: `${name}, ${shownAs}`, widgets: () => widgetsOf(view) }] : []),
    { label: sides.length > 1 ? "All views of both portfolios" : "All views of this portfolio", title: name, widgets: () => VIEWS.flatMap((v) => widgetsOf(v.id)) },
  ];
}

function ViewTabs({ shown }: { shown: Shown }) {
  const tabs = useOpenTabInSight<HTMLElement>(shown.view);
  return (
    <nav className="tabs" aria-label="Views" ref={tabs}>
      {VIEWS.map((v) => <a key={v.id} href={addressOf({ ...shown, view: v.id })} aria-current={v.id === shown.view ? "page" : undefined}><PageIcon page={v.label} />{v.label}</a>)}
    </nav>
  );
}

/** Why the page shows the first portfolio alone although a second one is chosen. */
function NoComparison({ id, alone, failed, loading, onRetry }: { id: string; alone: string; failed: boolean; loading: boolean; onRetry: () => void }) {
  const names = useQuery(portfoliosQuery).data ?? [];
  const name = id === ALL ? "All portfolios" : names.find((p) => p.portfolio_id === id)?.name ?? id;
  if (loading) return <p className="muted loading" role="status">{`Loading ${name}…`}</p>;
  if (!failed) return <p className="muted" role="status">{`${name} has no holdings yet, so there is nothing to compare. Load its holdings or pick another portfolio.`}</p>;
  return (
    <>
      <p className="error-text" role="alert">{`The comparison with ${name} could not be loaded. You see ${alone} alone.`}</p>
      <button type="button" onClick={onRetry}><Icon name="Refresh" />Try again</button>
    </>
  );
}

function keyFigures({ positions }: S["PortfolioPositions"]) {
  const t = totals(positions);
  return [
    { label: "Volume", value: formatVolume(t.market_value_eur) },
    { label: "Holdings", value: formatCount(t.holdings) },
    { label: "ESG score", value: formatScore(t.esg), unit: withCompanies("of 10", positions, "esg") },
    { label: "WACI", value: formatIntensity(t.waci), unit: withCompanies("tCO2e/EUR m", positions, "intensity") },
    { label: "Financed emissions", value: formatCount(t.financed_emissions_tco2e), unit: withCompanies("tCO2e", positions, "financed_12") },
    { label: "Emissions coverage", value: formatShare(t.coverage) },
  ].map((figure) => (figure.value === "–" ? { ...figure, unit: undefined } : figure));
}
