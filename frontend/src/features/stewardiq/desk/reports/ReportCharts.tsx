import { useMemo, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import "../../../../styles/voting.css";
import "../figures/figures.css";
import { paletteStyle } from "../../../../components/charts/palettes";
import { ShowSwitch, WidgetFrame } from "../../../../components/charts/widget/Widget";
import { WidgetGrid } from "../../../../components/charts/widget/WidgetGrid";
import { Icon } from "../../../../components/Icon";
import { useStableCallback } from "../../../../lib/useStableCallback";
import { DataTable } from "../../voting/DataTable";
import { select } from "../../voting/cube";
import { withFilters as inAddress } from "../../voting/filters";
import { hasChart, widthsOf } from "../../voting/layouts";
import { FIRST_LOOK } from "../../voting/look";
import { DetailsContext, OpenPageContext, type Detail, type OpenPage } from "../../voting/openDetails";
import { Content } from "../../voting/PageWidget";
import type { Behind, Shown } from "../figures/content";
import { fromStored } from "../figures/useDraft";
import { WidgetBody, isHidden } from "../figures/WidgetBody";
import { companyOf, deskAbout, filtersOf, sentences, votesAbout, widgetOf, type Chart, type DeskChart, type Picture, type VotesChart } from "./charts";
import type { ChartData, Charts } from "./useCharts";

const HIDDEN = "You may not see holdings.";
const nothing = () => {};
/** What a click into a chart opens beside the report. */
export type Clicked = { detail: Detail } | { behind: Behind };

/** The chart or the table alone, as it stands in the report and in its files. */
export function ChartBody({ chart, data, onClicked }: { chart: Chart; data: ChartData; onClicked?: (what: Clicked) => void }) {
  if (data.error) return <p className="error-text" role="alert">The data of this chart could not be loaded. <button type="button" className="link-button" onClick={data.retry}>Try again</button></p>;
  const body = chart.source === "votes" ? data.ofVotes && <OfVotes chart={chart} year={data.year} {...data.ofVotes} onClicked={onClicked} /> : data.shown && <OfDesk chart={chart} shown={data.shown} onClicked={onClicked} />;
  return body ? <div style={paletteStyle(chart.palette)}>{body}</div> : <p className="wg-note loading" role="status">Loading the data…</p>;
}

function OfVotes({ chart, year, votes, names, comparing, onClicked }: NonNullable<ChartData["ofVotes"]> & { chart: VotesChart; year: number; onClicked?: (what: Clicked) => void }) {
  const navigate = useNavigate();
  const widget = useMemo(() => widgetOf(chart), [chart]);
  const company = useMemo(() => companyOf(chart, votes), [chart, votes]);
  const filters = useMemo(() => { const own = filtersOf(chart, year); return company ? { ...company.filters, year: own.year } : own; }, [chart, year, company]);
  const selected = useMemo(() => select(votes, filters), [votes, filters]);
  const openPage = useStableCallback((...[view, to]: Parameters<OpenPage>) => void navigate(`/proxybeacon/analytics?${inAddress(new URLSearchParams({ view }), to)}`));
  const openDetail = useStableCallback((detail: Detail) => onClicked?.({ detail }));
  return (
    <OpenPageContext.Provider value={openPage}>
      <DetailsContext.Provider value={openDetail}>
        <Content widget={widget} votes={votes} selected={selected} filters={filters} names={names} values={chart.values} company={company} look={FIRST_LOOK} onLook={nothing} comparing={comparing} onCompared={nothing} />
      </DetailsContext.Provider>
    </OpenPageContext.Provider>
  );
}

/** The key figures say nothing about holdings in a report: people read it who may not see them. */
const withoutHoldings = (chart: DeskChart, shown: Shown): Shown =>
  chart.widget.kind === "key_figures" ? { ...shown, years: shown.years.map((y) => ({ ...y, emissions: null })) } : shown;

function OfDesk({ chart, shown, onClicked }: { chart: DeskChart; shown: NonNullable<ChartData["shown"]>; onClicked?: (what: Clicked) => void }) {
  const onOpen = useStableCallback((behind: Behind) => onClicked?.({ behind }));
  const clickable = !!onClicked;
  const all = useMemo(() => ({ ...withoutHoldings(chart, shown), onOpen: clickable ? onOpen : undefined }), [chart, shown, clickable, onOpen]);
  const widget = useMemo(() => fromStored(chart.widget), [chart]);
  return isHidden(chart.widget.kind, shown) ? <p className="wg-note">{HIDDEN}</p> : <WidgetBody widget={widget} shown={all} values={chart.values} />;
}

/** What stands under the title of a chart, once its data are there. */
export function aboutOf(chart: Chart, { ofVotes, shown, year }: ChartData): string[] {
  if (chart.source === "votes") return ofVotes ? votesAbout(chart, year, ofVotes.names, companyOf(chart, ofVotes.votes)) : [];
  return shown && !isHidden(chart.widget.kind, shown) ? deskAbout(chart, shown) : [];
}
export const mayBeTable = (chart: Chart) => (chart.source === "votes" ? hasChart(chart.widget.kind) : chart.widget.kind !== "key_figures");
const widthsFor = (chart: Chart): (2 | 3 | 4 | 6)[] => (chart.source === "votes" ? widthsOf(chart.widget.kind) : chart.widget.kind === "key_figures" ? [6] : [2, 3, 4, 6]);

function ReportChart({ chart, data, grip, editing, controls, onClicked }: { chart: Chart; data: ChartData; grip?: ReactNode; editing?: boolean; controls?: ReactNode; onClicked?: (what: Clicked) => void }) {
  return <WidgetFrame title={chart.widget.title} subtitle={sentences(aboutOf(chart, data))} grip={grip} editing={editing} controls={controls}><ChartBody chart={chart} data={data} onClicked={onClicked} /></WidgetFrame>;
}

/** A chart as it was when the report was sent for reading. */
function KeptChart({ chart, picture }: { chart: Chart; picture: Picture | undefined }) {
  if (!picture) return <WidgetFrame title={chart.widget.title}><p className="wg-note">{HIDDEN}</p></WidgetFrame>;
  return (
    <WidgetFrame title={picture.title} subtitle={picture.subtitle ?? undefined}>
      {picture.png && !chart.widget.table ? <img className="uk-picture" src={`data:image/png;base64,${picture.png}`} alt={picture.title} />
        : <DataTable label={picture.title} columns={picture.columns.map((name, i) => ({ name, number: i > 0 }))} rows={picture.rows.map((row, i) => ({ key: String(i), cells: row.map((v) => (typeof v === "number" ? v.toLocaleString("en-US") : (v ?? "–"))) }))} />}
    </WidgetFrame>
  );
}

type Props = { charts: Chart[]; data: ChartData; /** Of a report that was sent; null while they load. */ kept?: Picture[] | null };
/** The charts of one section to read, for a report that was sent as they were read. */
export function ShownCharts({ charts, data, kept, onClicked }: Props & { onClicked?: (what: Clicked) => void }) {
  if (!charts.length) return null;
  if (kept === null) return <p className="wg-note loading" role="status">Loading the charts…</p>;
  return (
    <div className="wg-grid-place"><div className="wg-grid">
      {charts.map((c) => <div key={c.id} className="wg-cell" data-width={c.widget.size}>{kept ? <KeptChart chart={c} picture={kept.find((p) => p.chart_id === c.id)} /> : <ReportChart chart={c} data={data} onClicked={onClicked} />}</div>)}
    </div></div>
  );
}

/** The charts of one section to change: moved by their grip, wider by their corner, everything else in the panel. */
export function EditedCharts({ section, all, data, edited, onEdit, onAdd, onClicked }: { section: string; all: Charts; data: ChartData; edited: string | null; onEdit: (id: string | null) => void; onAdd: () => void; onClicked: (what: Clicked) => void }) {
  const here = all.charts.filter((c) => c.section === section);
  const chart = (id: string) => here.find((c) => c.id === id)!;
  const replace = (next: Chart) => all.change(all.charts.map((c) => (c.id === next.id ? next : c)));
  const table = (c: Chart, on: boolean) => replace({ ...c, widget: { ...c.widget, table: on } } as Chart);
  return (
    <>
      <WidgetGrid items={here.map((c) => ({ id: c.id, title: c.widget.title, width: c.widget.size, widths: widthsFor(c) }))}
        onChange={(placed) => all.change([...all.charts.filter((c) => c.section !== section), ...placed.map(({ id, width }) => ({ ...chart(id), widget: { ...chart(id).widget, size: width } }) as Chart)])}>
        {(id, grip) => {
          const c = chart(id);
          const controls = (
            <>
              {mayBeTable(c) && <ShowSwitch show={c.widget.table ? "table" : "chart"} onShow={(show) => table(c, show === "table")} />}
              <button type="button" className="wg-button" aria-pressed={edited === id} aria-label={`Edit chart: ${c.widget.title}`} onClick={() => onEdit(edited === id ? null : id)}>Edit</button>
            </>
          );
          return <ReportChart chart={c} data={data} grip={grip} editing={edited === id} controls={controls} onClicked={onClicked} />;
        }}
      </WidgetGrid>
      <button type="button" className="wg-button uk-add" disabled={all.charts.length >= MOST_CHARTS} onClick={onAdd}><Icon name="Add" />Add a chart</button>
    </>
  );
}
const MOST_CHARTS = 30; // the server takes no more
