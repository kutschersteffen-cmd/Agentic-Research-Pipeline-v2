import { useCallback, useContext, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { paletteStyle } from "../../../components/charts/palettes";
import { ShowSwitch } from "../../../components/charts/widget/Widget";
import { moved } from "../../../components/charts/widget/grid";
import { WidgetGrid } from "../../../components/charts/widget/WidgetGrid";
import { PanelHost, PanelPortal } from "../../../components/PanelHost";
import { PanelHideContext, useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import type { Line } from "./api";
import { comparingOf, type CompareBy, type Comparing } from "./benchmark";
import { BenchmarkControls, BenchmarkLead } from "./BenchmarkWidgets";
import { findCompany, firstCompany } from "./company";
import { CompanyHead, CompanySearch } from "./CompanyBar";
import { OWN, fold, narrowed, select, type Votes } from "./cube";
import { DetailsPanel } from "./Details";
import { EditPanel } from "./EditPanel";
import { saveFile, scopeText, type FileFormat, type Sheet } from "./files";
import { FileStage } from "./FileStage";
import { Chips, FundMenu, YearSwitch } from "./FilterBar";
import { FiltersPanel } from "./FiltersPanel";
import { filtersOf, withFilters, type Filters } from "./filters";
import { everyYearIn, hasChart, suggestedTitle, widthsOf, type Page, type Widget } from "./layouts";
import { FIRST_LOOK, type Look } from "./look";
import { DetailsContext, OpenPageContext, headingOf, type Detail, type OpenPage } from "./openDetails";
import { PageBar } from "./PageBar";
import { PageWidget } from "./PageWidget";
import { ProposalFilters } from "./Proposals";
import { MOST_WIDGETS, useLayout } from "./useLayout";
import { useAddress } from "./useAddress";
import { useStable } from "./useStable";
import type { ChartStyle } from "./useChartStyle";
import type { NameOf } from "./names";

const PANEL = "voting-analytics";
/** What the right panel shows. `of`: the page or company the details were opened on; `who`: whose other votes they show. `titled`: the title of a new widget still follows its settings until the person writes one. */
type Panel = { kind: "filters" } | { kind: "widget"; id: string; adding: boolean; titled: boolean } | { kind: "details"; of: string; who: { filters: Filters } | null; detail: Detail };
/** `undo` belongs to the layout `of`; another one that was opened since is not changed. */
type Said = { text: string; undo?: () => void; of?: string; /** Stays until the next message. */ lasting?: boolean };

/** A page of widgets with its bar, its filters and its right panel. */
export function WidgetPage({ page, votes, names, style, onStyle, onOpenPage }: {
  page: Page; votes: Votes; names: NameOf; style: ChartStyle; onStyle: (style: ChartStyle) => void; onOpenPage: OpenPage;
}) {
  const [params, setParams] = useAddress();
  const asked = useMemo(() => filtersOf(params), [params]);
  const company = useMemo(() => (page !== "company" ? undefined : asked.company?.[0] ? findCompany(votes, asked.company[0]) : firstCompany(votes)), [page, votes, asked]);
  const filters = useMemo<Filters>(() => {
    const { year, region, sector } = asked;
    switch (page) {
      case "company": return { ...company?.filters, year }; // one company is looked at with all its votes
      case "benchmark": return { year, region, sector, source: [OWN] };
      case "proposals": return asked;
      default: return { ...asked, q: undefined }; // words filter the list of proposals only
    }
  }, [page, company, asked]);
  const setFilters = (next: Filters) => setParams((now) => withFilters(now, company ? { ...asked, year: next.year } : page === "benchmark" ? { ...next, source: undefined } : next), { replace: true });
  const [compare, by] = [params.get("compare"), params.get("by")];
  const comparing = useMemo(() => comparingOf(compare, by, votes), [compare, by, votes]);
  const setComparing = (change: { compare?: Comparing["with"]; by?: CompareBy }, next?: Filters) => setParams((now) => {
    const to = next ? withFilters(now, next) : new URLSearchParams(now);
    for (const [key, value] of Object.entries(change)) to.set(key, value);
    return to;
  }, { replace: !next });
  /** Our own votes are what the other pages show by themselves. */
  const openPage = useStable<Parameters<OpenPage>>((next, to) => onOpenPage(next, to.source?.[0] === OWN ? { ...to, source: undefined } : to));
  const goInto = useStable((by: CompareBy, key: string) => {
    if (by === "region" || by === "sector") setComparing({ by: "company" }, { ...filters, source: undefined, [by]: [key] });
    else if (by === "company") openPage("company", { company: [key], year: filters.year });
    else openPage("proposals", narrowed(filters, by, key));
  });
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
  const who = panel?.kind === "details" ? panel.who : null;
  const heading = panel?.kind === "filters" ? "Filters" : detail ? headingOf(detail) : edited ? (panel?.kind === "widget" && panel.adding ? "Add widget" : "Edit widget") : null;
  useContextSelection(useMemo<PanelSelection | null>(() => heading === null ? null : {
    title: heading, tabs: {}, panes: [{ id: PANEL, label: heading === "Filters" ? "Filters" : detail ? "Details" : "Widget", content: <PanelHost id={PANEL} /> }], clearOnEscape: closePanel,
  }, [heading, detail, closePanel]));
  const openDetail = useCallback((next: Detail) => {
    const whoOf = (line: Line) => ({ filters: { company: [line.isin ?? line.company], source: [line.source] } });
    setPanel((now) => ({ kind: "details", of: here, detail: next, who: company ?? (next.kind === "vote" ? whoOf(next.line) : now?.kind === "details" ? now.who : null) }));
    showPanel();
  }, [here, company, showPanel]);

  const [said, setSaid] = useState<Said | null>(null);
  useEffect(() => {
    if (!said || said.lasting) return;
    const timer = setTimeout(() => setSaid(null), 6000);
    return () => clearTimeout(timer);
  }, [said]);
  const [looks, setLooks] = useState<Record<string, Look>>({});
  const lookOf = (id: string) => looks[id] ?? FIRST_LOOK;
  const changeLook = useStable((id: string, change: Partial<Look>) => setLooks({ ...looks, [id]: { ...lookOf(id), ...change } }));
  /** The file that is being made. */
  const [file, setFile] = useState<{ format: FileFormat; widgets: Widget[]; title: string } | null>(null);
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
  if (page === "benchmark" && !votes.hasOwn) return <p className="wg-note">The comparison needs our own votes. None are loaded.</p>;
  if (!draft) return layout.error ? <p className="error-text" role="alert">{layout.error.message}</p> : <p className="wg-note" role="status">Loading the layout…</p>;

  const { widgets } = draft;
  const free = page === "overview" || page === "proposals"; // the pages with every filter
  const replace = (next: Widget) => layout.change(widgets.map((w) => (w.id === next.id ? next : w)));
  const add = () => { const id = layout.add(); added.current = id; open({ kind: "widget", id, adding: true, titled: false }); };
  const remove = (w: Widget) => {
    layout.remove(w);
    if (panel?.kind === "widget" && panel.id === w.id) closePanel();
    setSaid({ text: "Widget removed.", of: draft.key, undo: () => { layout.change(widgets); setSaid(null); } });
  };
  const move = (w: Widget, by: number) => layout.change(moved(widgets, w.id, widgets.indexOf(w) + by));
  const makeFile = file ? null : (format: FileFormat, title: string, of: Widget[]) => { setFile({ format, title, widgets: of }); setSaid({ text: "The file is being made.", lasting: true }); };
  const scope = (year: Filters["year"]) => scopeText(company ? { year } : { ...filters, year, source: page === "benchmark" ? undefined : filters.source }, names);
  const aboutOf = (w: Widget) => [company?.name, scope(everyYearIn(w.kind) ? undefined : filters.year)].filter(Boolean).join(". ");
  const sendFile = (sheets: Sheet[]) => {
    const color = String((paletteStyle(style.palette) as Record<string, string>)["--d0"]);
    return saveFile(file!.format, { title: file!.title, scope_text: [draft.title, scope(filters.year)].join(". "), widgets: sheets, color }).then(() => endFile("The file is saved."), (e: Error) => endFile(e.message.replace(/^\d{3}: /, "")));
  };
  const endFile = (text: string) => { setFile(null); setSaid({ text }); };
  const withTables = widgets.filter((w) => hasChart(w.kind));
  const allTables = withTables.length > 0 && withTables.every((w) => w.table);
  const actions = (w: Widget) => ({
    edit: () => open({ kind: "widget", id: w.id, adding: false, titled: true }),
    change: replace, duplicate: () => layout.duplicate(w), remove: () => remove(w), full: widgets.length >= MOST_WIDGETS,
    save: makeFile && ((format: FileFormat) => makeFile(format, company ? `${company.name}, ${w.title}` : w.title, [w])), look: lookOf(w.id), onLook: changeLook,
    earlier: widgets[0] === w ? null : () => move(w, -1), later: widgets.at(-1) === w ? null : () => move(w, 1),
  });
  return (
    <OpenPageContext.Provider value={openPage}>
    <DetailsContext.Provider value={openDetail}>
    <div className="va-page" style={paletteStyle(style.palette)}>
      <PageBar lead={search} page={page} layout={layout} draft={draft} filters={filters} style={style} onStyle={onStyle} onAdd={add} onFile={widgets.length && makeFile ? (format) => makeFile(format, company ? `${company.name}, voting report` : `Voting Analytics, ${page}`, widgets) : null} onSay={(text, lasting) => setSaid({ text, lasting })} />
      <div className="va-filters">
        {free && <FundMenu votes={votes} filters={filters} onChange={setFilters} onSay={(text) => setSaid({ text })} />}
        {page === "benchmark"
          ? <BenchmarkControls votes={votes} years={years} filters={filters} comparing={comparing} names={names} onFilters={setFilters} onCompare={setComparing} />
          : <YearSwitch years={years} filters={filters} onChange={setFilters} />}
        {free && <button type="button" className="va-button" aria-pressed={panel?.kind === "filters"} onClick={() => open({ kind: "filters" })}>Filters</button>}
        {page === "proposals" && <label className="va-check"><input type="checkbox" checked={!!filters.against_only} onChange={(e) => setFilters({ ...filters, against_only: e.target.checked || undefined })} />Against management only</label>}
        {withTables.length > 0 && <ShowSwitch show={allTables ? "table" : "chart"} onShow={(show) => layout.change(widgets.map((w) => (hasChart(w.kind) ? { ...w, table: show === "table" } : w)))} all />}
        {free && <Chips filters={filters} names={names} onChange={setFilters} withBox={page === "proposals"} />}
      </div>
      {page === "proposals" && <ProposalFilters votes={votes} filters={filters} names={names} onChange={setFilters} />}
      {page === "benchmark" && <BenchmarkLead votes={votes} filters={filters} comparing={comparing} names={names} />}
      {company && <CompanyHead votes={votes} selected={now} company={company} year={filters.year} names={names} />}
      {draft.missing && <p className="wg-note" role="status">The layout in this link no longer exists. This is the ready-made one.</p>}
      {!widgets.length && <p className="wg-note">This layout is empty. Add the first widget; it starts as a chart.</p>}
      <WidgetGrid items={widgets.map((w) => ({ id: w.id, title: w.title, width: w.size, widths: widthsOf(w.kind) }))}
        onChange={(placed) => layout.change(placed.map(({ id, width }) => ({ ...widgets.find((w) => w.id === id)!, size: width })))}>
        {(id, grip) => {
          const w = widgets.find((x) => x.id === id)!;
          return <PageWidget widget={w} grip={grip} editing={edited === w} votes={votes} selected={w.kind === "key_figures" ? now : selected} filters={drawnFilters} names={names} values={style.values} company={company} comparing={comparing} onCompared={goInto} {...actions(w)} />;
        }}
      </WidgetGrid>
      <button type="button" className="va-add" disabled={widgets.length >= MOST_WIDGETS} onClick={add}>+ Add widget</button>
      <PanelPortal id={PANEL}>
        {panel?.kind === "filters" && <FiltersPanel votes={votes} filters={filters} names={names} onChange={setFilters} onDone={closePanel} />}
        {detail && <div style={paletteStyle(style.palette)}><DetailsPanel detail={detail} company={who} elsewhere={page !== "company"} votes={votes} names={names} /></div>}
        {panel?.kind === "widget" && edited && (
          <EditPanel page={page} widget={edited} onDone={closePanel} onRemove={() => remove(edited)}
            onChange={(next) => {
              const written = next.title !== edited.title;
              if (written) setPanel({ ...panel, titled: true });
              replace(panel.titled || written ? next : { ...next, title: suggestedTitle(next) });
            }} />
        )}
      </PanelPortal>
      {file && <FileStage widgets={file.widgets} format={file.format} aboutOf={aboutOf} palette={style.palette} lookOf={lookOf} onDrawn={(sheets) => void sendFile(sheets)} onFailed={endFile}
        votes={votes} selected={now} filters={filters} names={names} values={style.values} company={company} comparing={comparing} />}
      <div className="va-toast" role="status" data-shown={said !== null || undefined}>{said?.text}{said?.undo && said.of === draft.key && <button type="button" onClick={said.undo}>Undo</button>}</div>
    </div>
    </DetailsContext.Provider>
    </OpenPageContext.Provider>
  );
}
