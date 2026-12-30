import { HiddenRows } from "../../../components/ui/HiddenRows";
import { RowsLoading } from "../../../components/ui/RowsLoading";
import { Suspense, lazy, useContext, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { FilterButton } from "../../../components/workbench/FilterButton";
import { detailOf } from "../../../lib/board";
import { PanelHideContext } from "../../../lib/contextPanel";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { Switch } from "../voting/Switch";
import { AddCompany, type Picked } from "./AddCompany";
import { downloadList, useEngagementList, useListChange, useListYears, type Change, type Scope } from "./api";
import { ChangeThemes } from "./ChangeThemes";
import { CompanyProfile } from "./CompanyProfile";
import { CompanyTable } from "./CompanyTable";
import { engagedCount, fileQuery, filterOptions, isPastYear, shownCompanies, yearOf, yearsToPick, type Filters, type List, type Listed, type State, type ThemeId } from "./engagementList";
import { DeskSearch } from "./DeskSearch";
import { Frame, Waiting } from "./DeskPage";
import { LoadList } from "./LoadList";
import { useThemeNames } from "./standardsApi";
import { TakeOff } from "./TakeOff";
import { Icon } from "../../../components/Icon";
import { EmptyCard } from "../../../components/EmptyCard";

/** Loaded with its charts only when they are asked for. */
const FigureBoard = lazy(() => import("./figures/FigureBoard").then((x) => ({ default: x.FigureBoard })));

const UNDONE = "Undone";
/** What was just stored, and the change that takes it back. A loaded file has none. */
type Notice = { text: string; undo?: Change };

const themesBefore = (c: Listed) => ({ themes: c.themes as ThemeId[], individual_theme: c.individual_theme, reason: UNDONE });

function NoticeLine({ year, notice, onDone }: { year: number; notice: Notice; onDone: (notice: Notice | null) => void }) {
  const undo = useListChange(year);
  return (
    <span className="dk-notice" role="status">
      <span>{undo.isError ? detailOf(undo.error) : notice.text}</span>
      {notice.undo && <button type="button" className="link-button" disabled={undo.isPending} onClick={() => undo.mutate(notice.undo!, { onSuccess: () => onDone(null) })}>Undo</button>}
      {!notice.undo && <button type="button" className="link-button dk-notice-close" onClick={() => onDone(null)}>Close</button>}
    </span>
  );
}

/** `List | Charts`: the same list as rows or as charts. The address keeps the choice. */
function ViewSwitch({ year, charts }: { year: number; charts: boolean }) {
  const navigate = useNavigate();
  return <Switch label="Show the list as" options={{ list: "List", charts: "Charts" }} value={charts ? "charts" : "list"} onChange={(view) => void navigate(`/stewardiq/companies?${view === "charts" ? "view=charts&" : ""}year=${year}`)} />;
}

function basisOf({ year, held_companies, holdings_as_of }: List): string {
  if (isPastYear(year)) return `Closed on 31 December ${year}`;
  if (held_companies === null) return "You may not see holdings.";
  return holdings_as_of ? `Holdings of ${dayMonth(holdings_as_of)}` : "No holdings loaded";
}

type Tool = { onAdd: (company: Picked | null) => void; onLoad: () => void };

type Panel = { id: string; show: "profile" | "themes" };
type ListProps = { list: List; years: number[]; mayChange: boolean; notice: Notice | null; onNotice: (notice: Notice | null) => void; onYear: (year: number) => void } & Tool;

/** The list of one year with its filters, and the profile of the company that was clicked. */
function YearList({ list, years, mayChange, notice, onNotice, onYear, onAdd, onLoad }: ListProps) {
  const { year } = list;
  const [scope, setScope] = useState<Scope>("list");
  const [filters, setFilters] = useState<Filters>({});
  const [state, setState] = useState<State>("all");
  const [cleared, setCleared] = useState(0); // a new table, so that its own search is empty again
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const held = useEngagementList(year, "held", scope === "held");
  const file = useMutation({ mutationFn: () => downloadList(year, fileQuery(filters, state, scope)) });
  const names = useThemeNames();
  const past = isPastYear(year);
  const companies = (scope === "held" ? held.data?.companies : list.companies) ?? [];
  const shown = shownCompanies(companies, filters, state);
  const open = panel && companies.find((c) => c.company_uuid === panel.id);
  const close = () => { setPanel(null); hidePanel(); };
  const filter = (name: string, field: keyof Filters) => ({
    name, options: filterOptions(companies, field, names), value: filters[field] ?? null, onChange: (value: string | null) => setFilters({ ...filters, [field]: value ?? undefined }),
  });
  const error = held.error ?? file.error;
  const none = scope === "list" && companies.length === 0;
  const scopes = { list: `Engagement list ${year}, ${list.companies.length}`, ...(list.held_companies !== null && { held: `All ${list.held_companies} companies` }) } as Record<Scope, string>;
  return (
    <>
      <div className="pf-filters dk-bar">
        <DeskSearch />
        <select aria-label="Year" value={year} onChange={(e) => { close(); onYear(Number(e.target.value)); }}>{years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
        <Switch label="Companies shown" options={scopes} value={scope} onChange={setScope} />
        {!none && <span className="dk-filter"><FilterButton groups={[filter("Theme", "theme"), filter("Lead", "lead"), filter("Stage", "stage"), filter("Sector", "sector"), filter("Region", "region")].filter((g) => g.options.length > 0)} /></span>}
        <span className="pf-end wg-actions">
          {mayChange && !past && <button type="button" className="wg-button" onClick={() => onAdd(null)}><Icon name="Add" />Add company</button>}
          {mayChange && !past && !none && <button type="button" className="wg-button" onClick={onLoad}><Icon name="Upload" />Load list</button>}
          {!none && <button type="button" className="wg-button" disabled={file.isPending} aria-busy={file.isPending} onClick={() => file.mutate()}><Icon name="Download" />Export</button>}
        </span>
      </div>
      <div className="dk-lead">
        {!none && <b>{engagedCount(companies)} of {companies.length} engaged in {year}</b>}
        {notice && <NoticeLine key={notice.text} year={year} notice={notice} onDone={onNotice} />}
        <span className="muted dk-basis">{basisOf(list)}</span>
        {!none && <Switch label="Engaged" options={{ all: "All", engaged: "Engaged", open: past ? "Not engaged" : "Not yet" }} value={state} onChange={setState} />}
        <ViewSwitch year={year} charts={false} />
      </div>
      {error && <p className="error-text" role="alert">{detailOf(error)}</p>}
      {/* above the table: under its search field the table keeps its height, and this would stand below the window */}
      {companies.length > 0 && shown.length === 0 && <p className="muted">No company matches the filters.</p>}
      <HiddenRows hidden={companies.length - shown.length} unit={["company is", "companies are"]} onShowAll={() => { setFilters({}); setState("all"); setCleared(cleared + 1); }} />
      {companies.length > 0 && <CompanyTable key={cleared} year={year} companies={shown} total={companies.length} openId={open ? open.company_uuid : null} mayChange={mayChange} seesHoldings={list.held_companies !== null} onOpen={(id) => setPanel({ id, show: "profile" })} />}
      {scope === "held" && held.isPending && <RowsLoading rows={10} what="Loading…" compact />}
      {none && <EmptyCard title={`There is no engagement list for ${year} yet.`}>{mayChange && !past && <button type="button" onClick={onLoad}><Icon name="Upload" />Load list</button>}</EmptyCard>}
      {companies.some((c) => c.simulated) && <p className="muted">Some entries are example data.</p>}
      {open && panel.show === "profile" && (
        <CompanyProfile key={open.company_uuid} company={open} list={list} mayChange={mayChange} onClose={close}
          onChangeThemes={() => setPanel({ id: open.company_uuid, show: "themes" })}
          onAdd={() => onAdd({ id: open.company_uuid, name: open.name, isin: open.isin })}
          takeOff={<TakeOff year={year} company={open} onDone={() => {
            onNotice({ text: `${open.name} taken off the list.`, undo: { kind: "add", body: { ...themesBefore(open), company_uuid: open.company_uuid, lead: open.lead, why: open.why } } });
            close();
          }} />} />
      )}
      {open && panel.show === "themes" && (
        <ChangeThemes key={open.company_uuid} year={year} company={open} onClose={close} onCancel={() => setPanel({ id: open.company_uuid, show: "profile" })}
          onSaved={() => {
            onNotice({ text: `Themes of ${open.name} changed.`, undo: { kind: "themes", company: open.company_uuid, body: themesBefore(open) } });
            setPanel({ id: open.company_uuid, show: "profile" });
          }} />
      )}
    </>
  );
}

/** The list of one year as charts (slice 3). */
function YearCharts({ list, years, onYear }: Pick<ListProps, "list" | "years" | "onYear">) {
  const lead = <><b>{engagedCount(list.companies)} of {list.companies.length} engaged in {list.year}</b><span className="muted dk-basis">{basisOf(list)}</span></>;
  return <Suspense fallback={<p className="muted loading" role="status">Loading…</p>}><FigureBoard place="companies" year={list.year} years={years} onYear={onYear} lead={lead} after={<ViewSwitch year={list.year} charts />} /></Suspense>;
}

/** `#/stewardiq/companies[/add|/load]?year=[&view=charts]` (spec engagement-desk, slice 1): the engagement list of a year, and the two ways to fill it. */
export function CompaniesPage({ view }: { view?: string }) {
  const [params, setParams] = useSearchParams();
  const charts = !view && params.get("view") === "charts";
  const year = yearOf(params.get("year"));
  const navigate = useNavigate();
  const [notice, setNotice] = useState<Notice | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const [adding, setAdding] = useState<Picked | null>(null);
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  const list = useEngagementList(year);
  const stored = useListYears().data ?? [];
  const picked = yearsToPick(stored.map((y) => y.year), year);
  const go = (to: "" | "/add" | "/load", y = year) => { if (to || y !== year) setNotice(null); void navigate(`/stewardiq/companies${to}?year=${y}`); };
  const onAdd = (company: Picked | null) => { hidePanel(); setAdding(company); go("/add"); };
  const title = view === "add" ? `Add to engagement list ${year}` : view === "load" ? "Load engagement list" : "Companies";
  return (
    <Frame title={title}>
      {view && <p className="dk-back"><a href={`#/stewardiq/companies?year=${year}`}>Engagement list {year}</a></p>}
      <Waiting query={list} />
      {list.data && view === "add" && (
        <AddCompany year={year} seesHoldings={list.data.held_companies !== null} company={adding} onCancel={() => go("")}
          onAdded={(c) => { setNotice({ text: `${c.name} added.`, undo: { kind: "remove", company: c.id, reason: UNDONE } }); go(""); }} />
      )}
      {list.data && view === "load" && <LoadList key={year} year={year} onCancel={() => go("")} onSaved={() => { setNotice({ text: "The list is saved." }); go(""); }} />}
      {list.data && charts && <YearCharts list={list.data} years={picked} onYear={(y) => setParams((now) => { const next = new URLSearchParams(now); next.set("year", String(y)); return next; })} />}
      {list.data && !view && !charts && (
        <YearList key={year} list={list.data} years={picked} mayChange={mayChange} notice={notice} onNotice={setNotice} onYear={(y) => go("", y)} onAdd={onAdd} onLoad={() => { hidePanel(); go("/load"); }} />
      )}
    </Frame>
  );
}
