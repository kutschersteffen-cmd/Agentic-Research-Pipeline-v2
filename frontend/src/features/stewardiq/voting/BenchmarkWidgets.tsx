import { WidgetChart } from "../../../components/charts/widget/WidgetChart";
import type { Figure } from "../../../components/charts/widget/figure";
import { COMPARE_BY, COMPARE_LABEL, benchmarkOf, sharesByYear, type Benchmark, type Comparing, type CompareBy } from "./benchmark";
import { shareOf } from "./company";
import { OWN, fold, select, type Votes } from "./cube";
import { DataTable } from "./DataTable";
import { YearSwitch, type Change } from "./FilterBar";
import type { Filters } from "./filters";
import { GapChart } from "./GapChart";
import type { Widget } from "./layouts";
import { INDEX_FUND, count, percent, points, type NameOf } from "./names";

/** What the page `Benchmark` has of its own: its controls, its lead sentence and its widgets. */

export type BenchmarkProps = { widget: Widget; votes: Votes; filters: Filters; comparing: Comparing; names: NameOf; values: boolean; onRow: (by: CompareBy, key: string) => void };

const OUR_AVERAGE = "Average of all our votes";
const WHY_OWN = "The filing of the index fund sorts items into other categories than our data. So categories are compared with the average of all our own votes.";
const MOST_ROWS = 60;

export function BenchmarkControls({ votes, years, filters, comparing, names, onFilters, onCompare }: {
  votes: Votes; years: string[]; filters: Filters; comparing: Comparing; names: NameOf; onFilters: Change; onCompare: (change: { compare?: Comparing["with"]; by?: CompareBy }) => void;
}) {
  const own = select(votes, { source: [OWN] });
  const choice = (key: "region" | "sector", label: string, all: string) => (
    <select aria-label={label} value={filters[key]?.[0] ?? ""} onChange={(e) => onFilters({ ...filters, [key]: e.target.value ? [e.target.value] : undefined })}>
      <option value="">{all}</option>
      {fold(own, [key]).map((g) => g.keys[0]).sort().map((value) => <option key={value} value={value}>{names(key, value)}</option>)}
    </select>
  );
  return (
    <>
      <label className="va-inline">Compare with
        <select value={comparing.with} onChange={(e) => onCompare({ compare: e.target.value as Comparing["with"] })}>
          <option value="filed" disabled={!votes.hasFiled || comparing.by === "category"}>{`${INDEX_FUND}, same meetings`}</option>
          <option value="own">Our own average</option>
        </select>
      </label>
      <label className="va-inline">by
        <select aria-label="Compare by" value={comparing.by} onChange={(e) => onCompare({ by: e.target.value as CompareBy })}>
          {COMPARE_BY.map((d) => <option key={d} value={d}>{COMPARE_LABEL[d]}</option>)}
        </select>
      </label>
      <YearSwitch years={years} filters={filters} onChange={onFilters} />
      <span className="va-inline">in {choice("region", "Region", "all regions")}{choice("sector", "Sector", "all sectors")}</span>
    </>
  );
}

/** The answer in one sentence. */
export function BenchmarkLead({ votes, filters, comparing, names }: Pick<BenchmarkProps, "votes" | "filters" | "comparing" | "names">) {
  const found = benchmarkOf(votes, filters, comparing);
  return <header className="va-company va-lead-only"><p className="va-lead">{leadOf(found, filters, comparing, names)}</p></header>;
}

function leadOf({ meetings, ours, other, rows }: Benchmark, { region, sector }: Filters, comparing: Comparing, names: NameOf): string {
  const share = shareOf(ours);
  if (share === null) return "There is no meeting in this selection.";
  if (comparing.with === "filed") return `At the ${count(meetings)} meetings where both voted, we voted against management on ${percent(share)} of items, the index fund on ${percent(other ?? 0)}.`;
  const [widest] = rows;
  const all = region?.length || sector?.length ? ` in this selection, and on ${percent(other ?? 0)} of all items` : "";
  return `We vote against management on ${percent(share)} of items${all}.${widest && rows.length > 1 ? ` ${names(comparing.by, widest.key)} is furthest from the average, at ${percent(widest.ours)}.` : ""}`;
}

const NEXT_STEP: Partial<Record<CompareBy, string>> = { company: "Open the company to see the items behind it.", region: "Click a row to see its companies.", sector: "Click a row to see its companies." };

export function HowToRead({ votes, filters, comparing }: Pick<BenchmarkProps, "votes" | "filters" | "comparing">) {
  const own = comparing.with === "own";
  const compared = comparing.forced ? WHY_OWN
    : own ? "Every group of our own votes against the average of all our own votes in the period."
    : `Our votes and the votes in the public N-PX filing of an ${INDEX_FUND}, only at the ${count(benchmarkOf(votes, filters, comparing).meetings)} meetings where both voted.`;
  return (
    <div className="va-how">
      <div><h3>What is compared</h3><p>{compared}</p></div>
      <div><h3>How to read it</h3><p>{`Each row has two dots: our share against management and ${own ? "our own average" : "the index fund"}. The longer the line between them, the more we differ, in percentage points.`}</p></div>
      <div><h3>What to do with it</h3><p>Start at the top. A wide gap is a position we should be able to explain. <span data-screen>{NEXT_STEP[comparing.by] ?? "Click a row to see the proposals behind it."}</span></p></div>
    </div>
  );
}

export function GapView({ widget, votes, filters, comparing, names, onRow }: BenchmarkProps) {
  const { by } = comparing;
  const own = comparing.with === "own";
  const { ours, rows } = benchmarkOf(votes, filters, comparing);
  if (!rows.length) return <p className="wg-note">{`${ours.items ? "No row has enough votes to compare" : "No meetings"} in this selection. Widen the region, sector or year.`}</p>;
  const shown = rows.slice(0, MOST_ROWS);
  const other = own ? "Our average" : "Index fund";
  const notes = [comparing.forced && WHY_OWN, leastNote(by, own), rows.length > shown.length && `Shown: the ${MOST_ROWS} widest gaps of ${count(rows.length)}.`].filter(Boolean).join(" ");
  const figure: Figure = {
    title: `Share against management by ${COMPARE_LABEL[by].toLowerCase()}`, format: percent, series: [{ name: "Our votes", color: 1 }, { name: other, color: 0 }], ...(by === "company" && { max: 100 }),
    rows: shown.map((r) => ({ key: r.key, label: names(by, r.key), values: [r.ours, r.other], onOpen: () => onRow(by, r.key) })),
  };
  return (
    <>
      {widget.table ? (
        <DataTable label={widget.title} columns={[{ name: COMPARE_LABEL[by], long: true }, ...["Our items", "Our share against", other, "Gap, points"].map((name) => ({ name, number: true }))]}
          rows={shown.map((r) => ({ key: r.key, onOpen: () => onRow(by, r.key), cells: [names(by, r.key), count(r.items), percent(r.ours), percent(r.other), points(r.gap)] }))} />
      ) : <GapChart figure={figure} />}
      {notes && <p className="wg-note">{notes}</p>}
    </>
  );
}

function leastNote(by: CompareBy, own: boolean): string | null {
  if (by === "company") return "Companies with at least 8 of our items.";
  if (by === "country") return `Markets with at least ${own ? 100 : 30} of our items.`;
  return by === "topic" ? "Topics with at least 5 of our items, found by key words." : null;
}

export function OverTheYears({ widget, votes, filters, comparing, values }: BenchmarkProps) {
  const rows = sharesByYear(votes, filters, comparing);
  const other = comparing.with === "own" ? OUR_AVERAGE : "Index fund";
  if (!rows.some((r) => r.items)) return <p className="wg-note">No meetings in this selection. Widen the region or sector.</p>;
  if (widget.table) {
    const share = (v: number | null) => (v === null ? "–" : percent(v));
    return (
      <DataTable label={widget.title} columns={[{ name: "Year" }, ...["Our items", "Our share against", other].map((name) => ({ name, number: true }))]}
        rows={rows.map((r) => ({ key: r.year, cells: [r.year, count(r.items), share(r.ours), share(r.other)] }))} />
    );
  }
  const figure: Figure = {
    title: widget.title, format: percent, overTime: true, compared: true, series: [{ name: "Our votes", color: 1 }, { name: other, color: 0 }],
    rows: rows.map((r) => ({ key: r.year, label: r.year, values: [r.ours, r.items ? r.other : null] })),
  };
  return <WidgetChart type="line" figure={figure} values={values} />;
}
