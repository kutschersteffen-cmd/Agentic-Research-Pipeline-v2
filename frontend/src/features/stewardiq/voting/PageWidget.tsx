import { memo, useMemo, type ComponentType, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ShowSwitch, WidgetFrame } from "../../../components/charts/widget/Widget";
import { WidgetChart } from "../../../components/charts/widget/WidgetChart";
import { WIDTH_LABEL } from "../../../components/charts/widget/grid";
import { apiMessage } from "../../../lib/apiError";
import { votingApi, votingKeys } from "./api";
import { COMPARE_LABEL, type CompareBy, type Comparing } from "./benchmark";
import { GapView, HowToRead, OverTheYears } from "./BenchmarkWidgets";
import type { Company } from "./company";
import { AgainstByYear, Agenda, ByCategory, ByPillar, ByYear, FundsHeld, MasterData, Peers, VotesAgainst, type CompanyProps } from "./CompanyWidgets";
import { narrowed, select, type Selected, type Votes } from "./cube";
import { DataTable } from "./DataTable";
import { FILE_FORMATS, type FileFormat } from "./files";
import { drawingOf, tableOf } from "./figures";
import { both, type Filters } from "./filters";
import { KeyFigures } from "./KeyFigures";
import { KINDS, hasChart, subtitle, widthsOf, type Widget } from "./layouts";
import type { Look } from "./look";
import { Menu, MenuItem } from "./Menu";
import type { NameOf } from "./names";
import { useOpenPage } from "./openDetails";
import { Proposals, SEARCHING, useProposalHeading } from "./Proposals";
import { BreachesView, RepeatsView } from "./Repeated";
import { VoteLines } from "./VoteLines";
import { WidgetSwitches } from "./WidgetSwitches";

type Actions = { edit: () => void; change: (w: Widget) => void; duplicate: () => void; remove: () => void; full: boolean; save: ((format: FileFormat) => void) | null; earlier: (() => void) | null; later: (() => void) | null };
type ShownProps = Actions & { widget: Widget; grip: ReactNode; editing: boolean; votes: Votes; selected: Selected; filters: Filters; names: NameOf; values: boolean; company: Company | undefined; comparing: Comparing; onCompared: (by: CompareBy, key: string) => void; look: Look; onLook: (id: string, change: Partial<Look>) => void };

/** The title as it is written, or with what the widget shows right now. */
export function WidgetTitle({ widget: w, filters, selected, comparing }: Pick<ShownProps, "widget" | "filters" | "selected" | "comparing">) {
  const proposals = useProposalHeading(filters, selected, w.kind === "proposals");
  if (w.kind === "proposals" && w.title === KINDS.proposals.title) return proposals === SEARCHING ? <span className="loading" role="status">{proposals}</span> : proposals;
  return w.kind === "gap" && w.title === KINDS.gap.title ? `${w.title} by ${COMPARE_LABEL[comparing.by].toLowerCase()}` : w.title;
}

/** One widget with its switch and its menu. */
export function PageWidget({ widget: w, grip, editing, votes, selected, filters, names, values, company, comparing, onCompared, look, onLook, ...act }: ShownProps) {
  const show = (table: boolean) => act.change({ ...w, table });
  const roomForSwitch = w.size > 2;
  const controls = (
    <>
      <WidgetSwitches kind={w.kind} table={w.table} onTable={show} look={look} onLook={(change) => onLook(w.id, change)} company={company} year={filters.year} />
      {hasChart(w.kind) && w.kind !== "timeline" && roomForSwitch && <ShowSwitch show={w.table ? "table" : "chart"} onShow={(s) => show(s === "table")} />}
      {roomForSwitch && <Menu className="wg-button" name={`Export ${w.title}`} label="Export" align="right">{(close) => <FileItems save={act.save} close={close} />}</Menu>}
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
              {!roomForSwitch && <><p>Export</p><FileItems save={act.save} close={close} /><hr /></>}
              {item("Remove", act.remove)}
            </>
          );
        }}
      </Menu>
    </>
  );
  return (
    <WidgetFrame title={<WidgetTitle widget={w} filters={filters} selected={selected} comparing={comparing} />} subtitle={subtitle(w, company !== undefined)} grip={grip} editing={editing} controls={controls}>
      <Content widget={w} votes={votes} selected={selected} filters={filters} names={names} values={values} company={company} look={look} onLook={onLook} comparing={comparing} onCompared={onCompared} />
    </WidgetFrame>
  );
}

/** `save`: null while a file is being made. */
export function FileItems({ save, close }: { save: ((format: FileFormat) => void) | null; close: () => void }) {
  return (Object.keys(FILE_FORMATS) as FileFormat[]).map((format) => <MenuItem key={format} disabled={!save} onClick={() => { close(); save?.(format); }}>{FILE_FORMATS[format]}</MenuItem>);
}

type ContentProps = Pick<ShownProps, "widget" | "votes" | "selected" | "filters" | "names" | "values" | "company" | "comparing" | "onCompared" | "look" | "onLook">;

const COMPANY_WIDGETS: Partial<Record<Widget["kind"], ComponentType<CompanyProps & { year: string[] | undefined }>>> = {
  against_by_year: AgainstByYear, by_category: ByCategory, by_year: ByYear, by_pillar: ByPillar, timeline: VotesAgainst, peers: Peers, master_data: MasterData, funds: FundsHeld, agenda: Agenda,
};

export const Content = memo(function Content({ widget: w, votes, selected: ofPage, filters: pageFilters, names, values, company, look, onLook, comparing, onCompared }: ContentProps) {
  const openPage = useOpenPage();
  // Only layouts from before the pages hold filters of their own.
  const filters = useMemo(() => (w.filters ? both(pageFilters, filledOnly(w.filters)) : pageFilters), [w.filters, pageFilters]);
  const selected = useMemo(() => (filters === pageFilters ? ofPage : select(votes, filters)), [filters, pageFilters, ofPage, votes]);
  const Special = COMPANY_WIDGETS[w.kind];
  if (Special) return company ? <Special widget={w} votes={votes} selected={selected} company={company} names={names} values={values} look={look} year={filters.year} /> : null;
  const compared = { widget: w, votes, filters, comparing, names, values, onRow: onCompared };
  switch (w.kind) {
    case "how_to_read": return <HowToRead {...compared} />;
    case "gap": return <GapView {...compared} />;
    case "over_the_years": return <OverTheYears {...compared} />;
    case "new_topics": return <NewTopics widget={w} votes={votes} filters={filters} names={names} values={values} />;
    case "proposals": return <Proposals widget={w} filters={filters} names={names} sort={look.sort} onSort={(sort) => onLook(w.id, { sort })} />;
    case "key_figures": return <KeyFigures widget={w} selected={selected} company={company} year={filters.year} />;
    case "vote_lines": return <VoteLines widget={w} filters={filters} names={names} againstOnly={look.againstOnly} />;
    case "breaches": return <BreachesView widget={w} votes={votes} filters={filters} names={names} values={values} />;
    case "repeats": return <RepeatsLoaded widget={w} votes={votes} filters={filters} names={names} values={values} />;
    default: return <Analysis widget={w} selected={selected} names={names} values={values} onOpen={(key) => openPage("proposals", narrowed(filters, w.group_by, key))} />;
  }
});

function RepeatsLoaded(props: Omit<Parameters<typeof RepeatsView>[0], "repeats">) {
  const repeats = useQuery({ queryKey: votingKeys.repeats, queryFn: votingApi.repeats, staleTime: Infinity });
  if (repeats.isError) return <p className="error-text" role="alert">{apiMessage(repeats.error)}</p>;
  return repeats.data ? <RepeatsView {...props} repeats={repeats.data} /> : <p className="wg-note loading" role="status">Loading votes…</p>;
}

/** Our items per topic, by year; as a table with their figures. */
function NewTopics({ widget, votes, filters, ...rest }: Pick<ShownProps, "widget" | "votes" | "filters" | "names" | "values">) {
  const openPage = useOpenPage();
  const everyYear = { ...filters, year: undefined };
  const chart: Widget = { ...widget, kind: "chart", group_by: "topic", then_by: widget.table ? null : "year", chart: "heatmap" };
  return <Analysis widget={chart} selected={select(votes, everyYear)} onOpen={(key) => openPage("proposals", narrowed(everyYear, "topic", key))} {...rest} />;
}

/** `onOpen`: what a click on a group of the chart does. */
function Analysis({ widget: w, selected, names, values, onOpen }: Pick<ShownProps, "widget" | "selected" | "names" | "values"> & { onOpen: (key: string) => void }) {
  const drawn = w.table ? null : drawingOf(w, selected, names, onOpen);
  const table = w.table ? tableOf(w, selected, names) : null;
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
