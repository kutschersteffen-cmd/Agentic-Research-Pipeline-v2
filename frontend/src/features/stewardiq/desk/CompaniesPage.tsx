import "../../../styles/portfolios.css";
import "../../../styles/widgets.css";
import "../../data_hub/companies/companyPanel.css";
import "../../data_hub/companies/companyStewardship.css";
import "./desk.css";
import { useContext, useState } from "react";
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
import { LoadList } from "./LoadList";
import { TakeOff } from "./TakeOff";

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
    </span>
  );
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
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const held = useEngagementList(year, "held", scope === "held");
  const file = useMutation({ mutationFn: () => downloadList(year, fileQuery(filters, state, scope)) });
  const past = isPastYear(year);
  const companies = (scope === "held" ? held.data?.companies : list.companies) ?? [];
  const shown = shownCompanies(companies, filters, state);
  const open = panel && companies.find((c) => c.company_uuid === panel.id);
  const close = () => { setPanel(null); hidePanel(); };
  const filter = (name: string, field: keyof Filters) => ({
    name, options: filterOptions(companies, field), value: filters[field] ?? null, onChange: (value: string | null) => setFilters({ ...filters, [field]: value ?? undefined }),
  });
  const error = held.error ?? file.error;
  const scopes = { list: `Engagement list ${year}, ${list.companies.length}`, ...(list.held_companies !== null && { held: `All ${list.held_companies} companies` }) } as Record<Scope, string>;
  const basis = past ? `Closed on 31 December ${year}` : list.held_companies === null ? "You may not see holdings." : list.holdings_as_of ? `Holdings of ${dayMonth(list.holdings_as_of)}` : "No holdings loaded";
  return (
    <>
      <div className="pf-filters dk-bar">
        <select aria-label="Year" value={year} onChange={(e) => { close(); onYear(Number(e.target.value)); }}>{years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
        <Switch label="Companies shown" options={scopes} value={scope} onChange={setScope} />
        <span className="dk-filter"><FilterButton groups={[filter("Theme", "theme"), filter("Lead", "lead"), filter("Stage", "stage"), filter("Sector", "sector"), filter("Region", "region")].filter((g) => g.options.length > 0)} /></span>
        <span className="pf-end wg-actions">
          {mayChange && !past && <button type="button" className="wg-button" onClick={() => onAdd(null)}>Add company</button>}
          {mayChange && !past && <button type="button" className="wg-button" onClick={onLoad}>Load list</button>}
          <button type="button" className="wg-button" disabled={file.isPending} aria-busy={file.isPending} onClick={() => file.mutate()}>Export</button>
        </span>
      </div>
      <div className="dk-lead">
        <b>{engagedCount(companies)} of {companies.length} engaged in {year}</b>
        {notice ? <NoticeLine key={notice.text} year={year} notice={notice} onDone={onNotice} /> : <span className="muted">{basis}</span>}
        <Switch label="Engaged" options={{ all: "All", engaged: "Engaged", open: past ? "Not engaged" : "Not yet" }} value={state} onChange={setState} />
      </div>
      {error && <p className="error-text" role="alert">{detailOf(error)}</p>}
      {companies.length > 0 && <CompanyTable year={year} companies={shown} total={companies.length} openId={open ? open.company_uuid : null} mayChange={mayChange} seesHoldings={list.held_companies !== null} onOpen={(id) => setPanel({ id, show: "profile" })} />}
      {companies.length > 0 && shown.length === 0 && <p className="muted">No company matches the filters.</p>}
      {scope === "held" && held.isPending && <p className="muted loading" role="status">Loading…</p>}
      {scope === "list" && companies.length === 0 && <p>There is no engagement list for {year} yet.</p>}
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

/** `#/stewardiq/companies[/add|/load]?year=` (spec engagement-desk, slice 1): the engagement list of a year, and the two ways to fill it. */
export function CompaniesPage({ view }: { view?: string }) {
  const [params] = useSearchParams();
  const year = yearOf(params.get("year"));
  const navigate = useNavigate();
  const [notice, setNotice] = useState<Notice | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const [adding, setAdding] = useState<Picked | null>(null);
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  const list = useEngagementList(year);
  const stored = useListYears().data ?? [];
  const go = (to: "" | "/add" | "/load", y = year) => { if (to || y !== year) setNotice(null); void navigate(`/stewardiq/companies${to}?year=${y}`); };
  const onAdd = (company: Picked | null) => { hidePanel(); setAdding(company); go("/add"); };
  const title = view === "add" ? `Add to engagement list ${year}` : view === "load" ? "Load engagement list" : "Companies";
  return (
    <div className="page wb-page pf-page dk-page">
      <header><div className="page-bar"><h1>{title}</h1></div></header>
      {view && <p className="dk-back"><a href={`#/stewardiq/companies?year=${year}`}>Engagement list {year}</a></p>}
      {list.isError && <p className="error-text" role="alert">{detailOf(list.error)} <button type="button" className="link-button" onClick={() => void list.refetch()}>Try again</button></p>}
      {list.isPending && <p className="muted loading" role="status">Loading…</p>}
      {list.data && view === "add" && (
        <AddCompany year={year} seesHoldings={list.data.held_companies !== null} company={adding} onCancel={() => go("")}
          onAdded={(c) => { setNotice({ text: `${c.name} added.`, undo: { kind: "remove", company: c.id, reason: UNDONE } }); go(""); }} />
      )}
      {list.data && view === "load" && <LoadList key={year} year={year} onCancel={() => go("")} onSaved={() => { setNotice({ text: "The list is saved." }); go(""); }} />}
      {list.data && !view && (
        <YearList key={year} list={list.data} years={yearsToPick(stored.map((y) => y.year), year)} mayChange={mayChange} notice={notice} onNotice={setNotice} onYear={(y) => go("", y)} onAdd={onAdd} onLoad={() => { hidePanel(); go("/load"); }} />
      )}
    </div>
  );
}
