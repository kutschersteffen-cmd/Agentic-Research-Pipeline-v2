import { memo, useCallback, useContext, useDeferredValue, useEffect, useMemo, useRef, useState, type ComponentType, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { paletteStyle } from "../../../components/charts/palettes";
import { ShowSwitch, WidgetFrame } from "../../../components/charts/widget/Widget";
import { WidgetChart } from "../../../components/charts/widget/WidgetChart";
import { WIDTH_LABEL, moved } from "../../../components/charts/widget/grid";
import { WidgetGrid } from "../../../components/charts/widget/WidgetGrid";
import { PanelHost, PanelPortal } from "../../../components/PanelHost";
import { PanelHideContext, useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { votingApi, votingKeys } from "./api";
import { findCompany, firstCompany, type Company } from "./company";
import { CompanyHead, CompanySearch } from "./CompanyBar";
import { AgainstByYear, Agenda, ByCategory, ByPillar, ByYear, FundsHeld, MasterData, Peers, VotesAgainst, type CompanyProps } from "./CompanyWidgets";
import { fold, select, type Selected, type Votes } from "./cube";
import { DataTable } from "./DataTable";
import { DetailsPanel } from "./Details";
import { EditPanel } from "./EditPanel";
import { Chips, FundMenu, YearSwitch } from "./FilterBar";
import { FiltersPanel } from "./FiltersPanel";
import { drawingOf, tableOf } from "./figures";
import { both, filtersOf, withFilters, type Filters } from "./filters";
import { KeyFigures } from "./KeyFigures";
import { hasChart, subtitle, suggestedTitle, widthsOf, type Page, type Widget } from "./layouts";
import { FIRST_LOOK, type Look } from "./look";
import { Menu, MenuItem } from "./Menu";
import { DetailsContext, headingOf, type Detail } from "./openDetails";
import { PageBar } from "./PageBar";
import { BreachesView, RepeatsView } from "./Repeated";
import { MOST_WIDGETS, useLayout } from "./useLayout";
import { useAddress } from "./useAddress";
import type { ChartStyle } from "./useChartStyle";
import type { NameOf } from "./names";
import { VoteLines } from "./VoteLines";
import { WidgetSwitches } from "./WidgetSwitches";

const PANEL = "voting-analytics";
/** What the right panel shows. `titled`: the title of a new widget still follows its settings until the person writes one. */
type Panel = { kind: "filters" } | { kind: "widget"; id: string; adding: boolean; titled: boolean } | { kind: "details"; of: string; detail: Detail };
/** `undo` belongs to the layout `of`; another one that was opened since is not changed. */
type Said = { text: string; undo?: () => void; of?: string; /** Stays until the next message. */ lasting?: boolean };

/** A page of widgets with its bar, its filters and its right panel. */
export function WidgetPage({ page, votes, names, style, onStyle }: { page: Page; votes: Votes; names: NameOf; style: ChartStyle; onStyle: (style: ChartStyle) => void }) {
  const [params, setParams] = useAddress();
  const asked = useMemo(() => filtersOf(params), [params]);
  const company = useMemo(() => (page !== "company" ? undefined : asked.company?.[0] ? findCompany(votes, asked.company[0]) : firstCompany(votes)), [page, votes, asked]);
  // One company is looked at with all its votes; only the year is chosen.
  const filters = useMemo<Filters>(() => (page === "company" ? { ...company?.filters, year: asked.year } : asked), [page, company, asked]);
  const setFilters = (next: Filters) => setParams((now) => withFilters(now, company ? { ...asked, year: next.year } : next), { replace: true });
  const pickCompany = (key: string) => setParams((now) => withFilters(now, { year: asked.year, company: [key] }));
  const layout = useLayout(page, params.get("layout"), (id) => setParams((now) => {
    const next = new URLSearchParams(now);
    if (id) next.set("layout", id); else next.delete("layout");
    return next;
  }));
  const { draft } = layout;

  const [panel, setPanel] = useState<Panel | null>(null);
  const showPanel = useShowPanel();
  const hidePanel = useContext(PanelHideContext);
  const open = (next: Panel) => { setPanel(next); showPanel(); };
  const closePanel = useCallback(() => { setPanel(null); hidePanel(); }, [hidePanel]);
  const edited = panel?.kind === "widget" ? draft?.widgets.find((w) => w.id === panel.id) : undefined;
  const here = company?.key ?? page; // details belong to what was on the page when they were opened
  const detail = panel?.kind === "details" && panel.of === here ? panel.detail : null;
  const heading = panel?.kind === "filters" ? "Filters" : detail ? headingOf(detail) : edited ? (panel?.kind === "widget" && panel.adding ? "Add widget" : "Edit widget") : null;
  useContextSelection(useMemo<PanelSelection | null>(() => heading === null ? null : {
    title: heading, tabs: {}, panes: [{ id: PANEL, label: heading === "Filters" ? "Filters" : detail ? "Details" : "Widget", content: <PanelHost id={PANEL} /> }], clearOnEscape: closePanel,
  }, [heading, detail, closePanel]));
  const openDetail = useCallback((next: Detail) => { setPanel({ kind: "details", of: here, detail: next }); showPanel(); }, [here, showPanel]);

  const [said, setSaid] = useState<Said | null>(null);
  useEffect(() => {
    if (!said || said.lasting) return;
    const timer = setTimeout(() => setSaid(null), 6000);
    return () => clearTimeout(timer);
  }, [said]);
  const added = useRef<string | null>(null);
  useEffect(() => {
    if (!added.current) return;
    document.querySelector(`[data-cell="${added.current}"]`)?.scrollIntoView({ block: "center" });
    added.current = null;
  });

  const { source } = filters;
  const years = useMemo(() => fold(select(votes, { source }), ["year"]).map((g) => g.keys[0]).filter(Boolean).sort(), [votes, source]);
  const now = useMemo(() => select(votes, filters), [votes, filters]);
  // The controls and the key figures answer at once; the other widgets follow.
  const drawnFilters = useDeferredValue(filters);
  const selected = useDeferredValue(now);
  const search = page === "company" && <CompanySearch votes={votes} company={company ?? null} onPick={pickCompany} />;
  if (company === null) {
    return (
      <div className="va-page">
        <div className="va-bar">{search}</div>
        <p className="wg-note" role="status">{`No votes on “${asked.company?.[0] ?? ""}” are stored. Search for another name or an ISIN.`}</p>
      </div>
    );
  }
  if (!draft) return layout.error ? <p className="error-text" role="alert">{layout.error.message}</p> : <p className="wg-note" role="status">Loading the layout…</p>;

  const { widgets } = draft;
  const replace = (next: Widget) => layout.change(widgets.map((w) => (w.id === next.id ? next : w)));
  const add = () => { const id = layout.add(); added.current = id; open({ kind: "widget", id, adding: true, titled: false }); };
  const remove = (w: Widget) => {
    layout.remove(w);
    if (panel?.kind === "widget" && panel.id === w.id) closePanel();
    setSaid({ text: "Widget removed.", of: draft.key, undo: () => { layout.change(widgets); setSaid(null); } });
  };
  const move = (w: Widget, by: number) => layout.change(moved(widgets, w.id, widgets.indexOf(w) + by));
  const withTables = widgets.filter((w) => hasChart(w.kind));
  const allTables = withTables.length > 0 && withTables.every((w) => w.table);
  const actions = (w: Widget) => ({
    edit: () => open({ kind: "widget", id: w.id, adding: false, titled: true }),
    change: replace, duplicate: () => layout.duplicate(w), remove: () => remove(w), full: widgets.length >= MOST_WIDGETS,
    earlier: widgets[0] === w ? null : () => move(w, -1), later: widgets.at(-1) === w ? null : () => move(w, 1),
  });
  return (
    <DetailsContext.Provider value={openDetail}>
    <div className="va-page" style={paletteStyle(style.palette)}>
      <PageBar lead={search} page={page} layout={layout} draft={draft} filters={filters} style={style} onStyle={onStyle} onAdd={add} onSay={(text, lasting) => setSaid({ text, lasting })} />
      <div className="va-filters">
        {!company && <FundMenu votes={votes} filters={filters} onChange={setFilters} onSay={(text) => setSaid({ text })} />}
        <YearSwitch years={years} filters={filters} onChange={setFilters} />
        {!company && <button type="button" className="va-button" aria-pressed={panel?.kind === "filters"} onClick={() => open({ kind: "filters" })}>Filters</button>}
        {withTables.length > 0 && <ShowSwitch show={allTables ? "table" : "chart"} onShow={(show) => layout.change(widgets.map((w) => (hasChart(w.kind) ? { ...w, table: show === "table" } : w)))} all />}
        {!company && <Chips filters={filters} names={names} onChange={setFilters} />}
      </div>
      {company && <CompanyHead votes={votes} selected={now} company={company} year={filters.year} names={names} />}
      {draft.missing && <p className="wg-note" role="status">The layout in this link no longer exists. This is the ready-made one.</p>}
      {!widgets.length && <p className="wg-note">This layout is empty. Add the first widget; it starts as a chart.</p>}
      <WidgetGrid items={widgets.map((w) => ({ id: w.id, title: w.title, width: w.size, widths: widthsOf(w.kind) }))}
        onChange={(placed) => layout.change(placed.map(({ id, width }) => ({ ...widgets.find((w) => w.id === id)!, size: width })))}>
        {(id, grip) => {
          const w = widgets.find((x) => x.id === id)!;
          return <Shown widget={w} grip={grip} editing={edited === w} votes={votes} selected={w.kind === "key_figures" ? now : selected} filters={drawnFilters} names={names} values={style.values} company={company} {...actions(w)} />;
        }}
      </WidgetGrid>
      <button type="button" className="va-add" disabled={widgets.length >= MOST_WIDGETS} onClick={add}>+ Add widget</button>
      <PanelPortal id={PANEL}>
        {panel?.kind === "filters" && <FiltersPanel votes={votes} filters={filters} names={names} onChange={setFilters} onDone={closePanel} />}
        {detail && <div style={paletteStyle(style.palette)}><DetailsPanel detail={detail} company={company ?? null} votes={votes} names={names} /></div>}
        {panel?.kind === "widget" && edited && (
          <EditPanel page={page} widget={edited} onDone={closePanel} onRemove={() => remove(edited)}
            onChange={(next) => {
              const written = next.title !== edited.title;
              if (written) setPanel({ ...panel, titled: true });
              replace(panel.titled || written ? next : { ...next, title: suggestedTitle(next) });
            }} />
        )}
      </PanelPortal>
      <div className="va-toast" role="status" data-shown={said !== null || undefined}>{said?.text}{said?.undo && said.of === draft.key && <button type="button" onClick={said.undo}>Undo</button>}</div>
    </div>
    </DetailsContext.Provider>
  );
}

type Actions = { edit: () => void; change: (w: Widget) => void; duplicate: () => void; remove: () => void; full: boolean; earlier: (() => void) | null; later: (() => void) | null };
type ShownProps = Actions & { widget: Widget; grip: ReactNode; editing: boolean; votes: Votes; selected: Selected; filters: Filters; names: NameOf; values: boolean; company: Company | undefined };

/** One widget with its switch and its menu. */
function Shown({ widget: w, grip, editing, votes, selected, filters, names, values, company, ...act }: ShownProps) {
  const [look, setLook] = useState<Look>(FIRST_LOOK);
  const show = (table: boolean) => act.change({ ...w, table });
  const roomForSwitch = w.size > 2;
  const controls = (
    <>
      <WidgetSwitches kind={w.kind} table={w.table} onTable={show} look={look} onLook={(change) => setLook({ ...look, ...change })} company={company} year={filters.year} />
      {hasChart(w.kind) && w.kind !== "timeline" && roomForSwitch && <ShowSwitch show={w.table ? "table" : "chart"} onShow={(s) => show(s === "table")} />}
      <Menu className="wg-button va-dots" name={`Options of ${w.title}`} label="⋯" align="right">
        {(close) => {
          const item = (text: string, go: () => void, more: { on?: boolean; disabled?: boolean } = {}) => <MenuItem key={text} {...more} onClick={() => { close(); go(); }}>{text}</MenuItem>;
          return (
            <>
              {item("Edit widget", act.edit)}
              {hasChart(w.kind) && !roomForSwitch && item(w.table ? "Show as chart" : "Show as table", () => show(!w.table))}
              {item("Duplicate", act.duplicate, { disabled: act.full })}
              <hr />
              <p>Width</p>
              {widthsOf(w.kind).map((size) => item(WIDTH_LABEL[size], () => act.change({ ...w, size }), { on: w.size === size }))}
              <hr />
              {item("Move forward", () => act.earlier?.(), { disabled: !act.earlier })}
              {item("Move back", () => act.later?.(), { disabled: !act.later })}
              <hr />
              {item("Remove", act.remove)}
            </>
          );
        }}
      </Menu>
    </>
  );
  return (
    <WidgetFrame title={w.title} subtitle={subtitle(w, company !== undefined)} grip={grip} editing={editing} controls={controls}>
      <Content widget={w} votes={votes} selected={selected} filters={filters} names={names} values={values} company={company} look={look} />
    </WidgetFrame>
  );
}

type ContentProps = Pick<ShownProps, "widget" | "votes" | "selected" | "filters" | "names" | "values" | "company"> & { look: Look };

const COMPANY_WIDGETS: Partial<Record<Widget["kind"], ComponentType<CompanyProps & { year: string[] | undefined }>>> = {
  against_by_year: AgainstByYear, by_category: ByCategory, by_year: ByYear, by_pillar: ByPillar, timeline: VotesAgainst, peers: Peers, master_data: MasterData, funds: FundsHeld, agenda: Agenda,
};

const Content = memo(function Content({ widget: w, votes, selected: ofPage, filters: pageFilters, names, values, company, look }: ContentProps) {
  // Only layouts from before the pages hold filters of their own.
  const filters = useMemo(() => (w.filters ? both(pageFilters, filledOnly(w.filters)) : pageFilters), [w.filters, pageFilters]);
  const selected = useMemo(() => (filters === pageFilters ? ofPage : select(votes, filters)), [filters, pageFilters, ofPage, votes]);
  const Special = COMPANY_WIDGETS[w.kind];
  if (Special) return company ? <Special widget={w} votes={votes} selected={selected} company={company} names={names} values={values} look={look} year={filters.year} /> : null;
  switch (w.kind) {
    case "key_figures": return <KeyFigures widget={w} selected={selected} company={company} year={filters.year} />;
    case "vote_lines": return <VoteLines widget={w} filters={filters} names={names} againstOnly={look.againstOnly} />;
    case "breaches": return <BreachesView widget={w} votes={votes} filters={filters} names={names} values={values} />;
    case "repeats": return <RepeatsLoaded widget={w} votes={votes} filters={filters} names={names} values={values} />;
    default: return <Analysis widget={w} selected={selected} names={names} values={values} />;
  }
});

function RepeatsLoaded(props: Omit<Parameters<typeof RepeatsView>[0], "repeats">) {
  const repeats = useQuery({ queryKey: votingKeys.repeats, queryFn: votingApi.repeats, staleTime: Infinity });
  if (repeats.isError) return <p className="error-text" role="alert">{(repeats.error as Error).message}</p>;
  return repeats.data ? <RepeatsView {...props} repeats={repeats.data} /> : <p className="wg-note" role="status">Loading votes…</p>;
}

function Analysis({ widget: w, selected, names, values }: Pick<ShownProps, "widget" | "selected" | "names" | "values">) {
  const drawn = useMemo(() => (w.table ? null : drawingOf(w, selected, names)), [w, selected, names]);
  const table = useMemo(() => (w.table ? tableOf(w, selected, names) : null), [w, selected, names]);
  if (!selected.meetings.length) return <p className="wg-note">No votes in this selection.</p>;
  const note = drawn?.note ?? table?.note;
  return (
    <>
      {drawn && <WidgetChart type={drawn.chart} figure={drawn.figure} values={values} />}
      {table && <DataTable label={w.title} columns={table.columns.map((name, i) => ({ name, number: i > 0 }))} rows={table.rows} />}
      {note && <p className="wg-note">{note}</p>}
    </>
  );
}

/** The filters stored with a widget, in the form the address has them. */
function filledOnly({ year, month, q, ...rest }: NonNullable<Widget["filters"]>): Filters {
  return { ...rest, year: year.map(String), month: month.map(String), ...(q && { q }) };
}
