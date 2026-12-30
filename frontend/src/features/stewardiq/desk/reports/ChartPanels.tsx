import { useMemo, useState } from "react";
import { SidePanel } from "../../../../components/workbench/SidePanel";
import { useListSearch } from "../../../../lib/useListSearch";
import { useMe } from "../../../../lib/reviewer";
import { DetailsPanel } from "../../voting/Details";
import { EditPanel as EditVotes } from "../../voting/EditPanel";
import { FundMenu } from "../../voting/FilterBar";
import { FilterFields } from "../../voting/FiltersPanel";
import type { Filters } from "../../voting/filters";
import { everyYearIn } from "../../voting/layouts";
import { headingOf } from "../../voting/openDetails";
import { StyleMenu } from "../../voting/StyleMenu";
import { BehindPanel } from "../figures/BehindPanel";
import { EditPanel as EditFigures } from "../figures/WidgetPanels";
import { fromStored } from "../figures/useDraft";
import { catalogue, filtersOf, pageOf, widgetOf, withFilters, withWidget, type Chart, type Offer, type VotesChart } from "./charts";
import type { Clicked } from "./ReportCharts";
import type { ChartData } from "./useCharts";

/** What the right panel shows of the charts of the report: which ones there are, the settings of one, and what a click into one opens. */

export function AddChart({ onAdd, onClose }: { onAdd: (offer: Offer) => void; onClose: () => void }) {
  const offers = useMemo(catalogue, []);
  const { shown, search } = useListSearch(offers, (o) => `${o.title} ${o.group}`, "Search charts");
  const groups = [...new Set(shown.map((o) => o.group))];
  return (
    <SidePanel title="Add a chart" tab="Charts" onClose={onClose}>
      <div className="dk-profile">
        <p className="muted">Every chart of the dashboards. You can change each one after you add it.</p>
        {search}
        {groups.map((group) => (
          <section key={group}>
            <h4>{group}</h4>
            <ul className="fg-kinds">
              {shown.filter((o) => o.group === group).map((o) => <li key={o.title}><span>{o.title}</span><button type="button" className="wg-button" aria-label={`Add ${o.title}`} onClick={() => onAdd(o)}>Add</button></li>)}
            </ul>
          </section>
        ))}
      </div>
    </SidePanel>
  );
}

type Editing = { chart: Chart; data: ChartData; onChange: (chart: Chart) => void; onRemove: () => void; onClose: () => void };

export function EditChart({ chart, data, onChange, onRemove, onClose }: Editing) {
  const mayChange = useMe()?.role !== "viewer";
  return (
    <SidePanel title="Edit chart" tab="Chart" onClose={onClose}>
      <div className="uk-edit">
        {chart.source === "votes"
          ? <EditVotes page={pageOf(chart.widget.kind)} widget={widgetOf(chart)} onChange={(next) => onChange(withWidget(chart, next))} onDone={onClose} onRemove={onRemove} />
          : data.shown && <EditFigures widget={fromStored(chart.widget)} shown={data.shown} mayChange={mayChange} onChange={(part) => onChange({ ...chart, widget: { ...chart.widget, ...part } })} onDone={onClose} onRemove={onRemove} />}
        <h4>Colours and numbers</h4>
        <StyleMenu className="wg-button" style={chart} onStyle={({ palette, values }) => onChange({ ...chart, palette, values })} />
        {chart.source === "votes" && data.ofVotes && <WhichVotes chart={chart} year={data.year} {...data.ofVotes} onChange={onChange} />}
      </div>
    </SidePanel>
  );
}

const ALL = "all";
function WhichVotes({ chart, year, votes, names, onChange }: NonNullable<ChartData["ofVotes"]> & { chart: VotesChart; year: number; onChange: (chart: Chart) => void }) {
  const [said, setSaid] = useState("");
  const filters = filtersOf(chart, year);
  const change = (next: Filters) => onChange(withFilters(chart, next, year));
  const years = useMemo(() => [...new Set([String(year), ...votes.meetings.map((m) => m.year)])].filter(Boolean).sort().reverse(), [votes, year]);
  return (
    <div className="va-panel">
      <h4>Which votes</h4>
      {!everyYearIn(chart.widget.kind) && (
        <label className="va-field">Year
          <select value={filters.year!.length > 1 ? ALL : filters.year![0]} onChange={(e) => change({ ...filters, year: e.target.value === ALL ? years : [e.target.value] })}>
            {years.map((y) => <option key={y} value={y}>{y}</option>)}
            {years.length > 1 && <option value={ALL}>All years</option>}
          </select>
        </label>
      )}
      <FundMenu votes={votes} filters={filters} onChange={change} onSay={setSaid} />
      {said && <p role="status">{said}</p>}
      <FilterFields votes={votes} filters={filters} names={names} onChange={change} />
    </div>
  );
}

/** What stands behind a mark of a chart, or the vote, the meeting or the reason that was clicked. */
export function ClickedPanel({ clicked, data, onClose }: { clicked: Clicked; data: ChartData; onClose: () => void }) {
  if ("behind" in clicked) return <SidePanel title={clicked.behind.title} tab="Details" onClose={onClose}><BehindPanel behind={clicked.behind} /></SidePanel>;
  const { detail } = clicked;
  const line = detail.kind === "vote" ? detail.line : null;
  return data.ofVotes && (
    <SidePanel title={headingOf(detail)} tab="Details" onClose={onClose}>
      <DetailsPanel detail={detail} company={line && { filters: { company: [line.isin ?? line.company], source: [line.source] } }} elsewhere votes={data.ofVotes.votes} names={data.ofVotes.names} />
    </SidePanel>
  );
}
