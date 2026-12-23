import { ChartPlace, WidgetChart } from "../../../components/charts/widget/WidgetChart";
import { Label, Svg, labelWidth } from "../../../components/charts/widget/marks";
import { isCut } from "../../../components/charts/widget/text";
import type { Figure } from "../../../components/charts/widget/figure";
import { OWN, yearsOfSource, type Votes } from "./cube";
import { DataTable, VoteDot } from "./DataTable";
import type { Filters } from "./filters";
import type { Widget } from "./layouts";
import { count, itemsText, type NameOf } from "./names";
import { breachesByCompany, breachesOf, isFiltered, repeatsIn, timesAgainst, yearsOf, type Breach, type Repeats } from "./repeated";

/** The two widgets about votes against that come back. */

type Props = { widget: Widget; votes: Votes; filters: Filters; names: NameOf; values: boolean };

const OWN_ONLY = "Repeated breaches are counted for our own votes only.";
const MOST_ROWS = 150;
const ranking = (title: string, series: string, rows: [key: string, label: string, value: number][]): Figure => ({
  title, format: count, additive: true, series: [{ name: series, color: 0 }], rows: rows.map(([key, label, value]) => ({ key, label, values: [value] })),
});
const tally = <T,>(list: T[], keyOf: (item: T) => string) => {
  const counts = new Map<string, number>();
  for (const item of list) counts.set(keyOf(item), (counts.get(keyOf(item)) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1]);
};

export function BreachesView({ widget, votes, filters, names, values }: Props) {
  if (!votes.hasOwn) return <p className="wg-note">{OWN_ONLY}</p>;
  const breaches = breachesOf(votes, filters);
  if (!breaches.length) return <p className="wg-note">No company was voted against under the same guideline in two or more years in this selection.</p>;
  const years = yearsOfSource(votes, OWN);
  const companies = breachesByCompany(breaches);
  const note = <p className="wg-note">The guideline is the one our published reason names; without one it follows from the type of item. Items judged case by case are left out.<span data-screen> All years.</span></p>;
  if (widget.measure === "meetings" && !widget.table) {
    const rows = tally(breaches, (b) => b.area).slice(0, 9).map(([area, n]): [string, string, number] => [area, names("area", area), n]);
    return <><WidgetChart type="ranking" figure={ranking(widget.title, "Companies", rows)} values={values} />{note}</>;
  }
  const every = new Set(breaches.filter((b) => yearsOf(b) === years.length).map((b) => b.company)).size;
  const sentence = (
    <p className="va-say">
      {`We voted against ${count(companies.length)} ${companies.length === 1 ? "company" : "companies"} under the same guideline in at least two years.`}
      {years.length > 2 && ` For ${count(every)} of them it was all ${years.length === 3 ? "three" : years.length} years.`}
    </p>
  );
  if (widget.table) {
    const columns = [{ name: "Company", long: true }, { name: "Subject" }, ...years.map((name) => ({ name, number: true })), { name: "Items against", number: true }, { name: "Years", number: true }];
    const rows = breaches.slice(0, MOST_ROWS).map((b) => ({
      key: `${b.company} ${b.area}`, cells: [names("company", b.company), names("area", b.area), ...years.map((y) => b.years[y] ?? "–"), b.items, `${yearsOf(b)} of ${years.length}`],
    }));
    return <>{sentence}<DataTable label={widget.title} columns={columns} rows={rows} total={breaches.length} />{breaches.length > MOST_ROWS && <p className="wg-note" data-screen>{`The first ${MOST_ROWS} of ${count(breaches.length)}.`}</p>}{note}</>;
  }
  return <>{sentence}<ChartPlace>{(width) => <DotMatrix title={widget.title} width={width} companies={companies.slice(0, 12)} breaches={breaches} years={years} names={names} />}</ChartPlace>{note}</>;
}

const ROW = 38;
const HEAD = 50;
const MORE = 64;

/** A row per company, a column per subject, and in each field one dot per year: filled when we voted against. */
function DotMatrix({ title, width, companies, breaches, years, names }: {
  title: string; width: number; companies: ReturnType<typeof breachesByCompany>; breaches: Breach[]; years: string[]; names: NameOf;
}) {
  const left = Math.max(labelWidth(width, companies.map((c) => names("company", c.company))), Math.min(260, width * 0.3));
  const every = tally(breaches, (b) => b.area).map(([area]) => area);
  let areas = every.slice(0, 7);
  const columnOf = () => (width - left - (areas.length < every.length ? MORE : 0)) / areas.length;
  while (areas.length > 2 && areas.some((area) => isCut(names("area", area), columnOf() - 10))) areas = areas.slice(0, -1);
  const column = columnOf();
  const step = Math.min(18, (column - 12) / years.length);
  return (
    <Svg title={title} width={width} height={HEAD + companies.length * ROW}>
      {areas.map((area, i) => <Label key={area} x={left + column * (i + 0.5)} y={HEAD / 2 - 6} text={names("area", area)} max={column - 10} anchor="middle" />)}
      {areas.length < every.length && <Label x={width - MORE / 2} y={HEAD / 2 - 6} text="Others" max={MORE} anchor="middle" />}
      {companies.map(({ company, breaches: own }, row) => {
        const y = HEAD + (row + 0.5) * ROW;
        const others = own.filter((b) => !areas.includes(b.area)).map((b) => names("area", b.area));
        return (
          <g key={company}>
            <Label x={left - 12} y={y} text={names("company", company)} max={left - 14} anchor="end" />
            <line className="wg-axis" x1={left} x2={width} y1={y + ROW / 2} y2={y + ROW / 2} />
            {areas.map((area, i) => {
              const breach = own.find((b) => b.area === area);
              if (!breach) return null;
              const x = left + column * (i + 0.5);
              const tip = [names("company", company), names("area", area), ...years.filter((yr) => breach.years[yr]).map((yr) => `${yr}: ${itemsText(breach.years[yr])}`)].join("\n");
              return (
                <g key={area} role="img" aria-label={tip.replaceAll("\n", ", ")}>
                  <rect className="wg-hit" x={x - column / 2 + 2} y={y - ROW / 2 + 2} width={column - 4} height={ROW - 4} data-tip={tip} />
                  {years.map((yr, j) => (
                    <circle key={yr} className="va-year" cx={x + (j - (years.length - 1) / 2) * step} cy={y} r={Math.min(6, step / 2 - 1)} data-against={breach.years[yr] ? true : undefined} />
                  ))}
                </g>
              );
            })}
            {others.length > 0 && <text x={width - MORE / 2} y={y + 5} textAnchor="middle" data-tip={[names("company", company), ...others].join("\n")}>{`+${others.length}`}</text>}
          </g>
        );
      })}
      <title>{`${title}. One dot per year, ${years.join(", ")}; a filled dot is a vote against.`}</title>
    </Svg>
  );
}

export function RepeatsView({ widget, votes, filters, names, values, repeats }: Props & { repeats: Repeats }) {
  if (!votes.hasOwn) return <p className="wg-note">{OWN_ONLY}</p>;
  const cases = repeatsIn(votes, repeats, filters);
  if (!cases.length) return <p className="wg-note">No repeat case in this selection.</p>;
  const years = yearsOfSource(votes, OWN);
  const byCompany = tally(cases, (r) => r.isin ?? r.company);
  const back = repeats.again + repeats.back;
  const share = (n: number) => `${Math.round((100 * n) / back)}%`;
  const sentence = (
    <p className="va-say">
      {`${count(cases.length)} items at ${count(byCompany.length)} companies were voted against at two or more meetings from ${years[0]} to ${years.at(-1)}.`}
      {!isFiltered(filters) && back > 0 && ` After a vote against, the same item came back ${count(back)} times. In ${share(repeats.again)} we voted against again, in ${share(repeats.back)} we no longer did.`}
    </p>
  );
  if (!widget.table) {
    const rows = byCompany.slice(0, 8).map(([key, n]): [string, string, number] => [key, names("company", key), n]);
    return <>{sentence}<WidgetChart type="ranking" figure={ranking("Companies with the most repeated items", "Repeated items", rows)} values={values} /><p className="wg-note">Repeated items per company, the most first.</p></>;
  }
  const columns = [{ name: "Company", long: true }, { name: "Item", long: true }, ...years.map((name) => ({ name, number: true })), { name: "Times against", number: true }];
  const rows = cases.slice(0, MOST_ROWS).map((r, i) => ({
    key: `${i}`,
    cells: [r.company, r.item, ...years.map((y) => {
      const at = r.meetings.filter((m) => m.date.startsWith(y));
      const against = at.some((m) => m.against);
      return at.length ? <VoteDot key={y} against={against} name={against ? "Against" : "Not against"} /> : "–";
    }), timesAgainst(r)],
  }));
  return <>{sentence}<DataTable label={widget.title} columns={columns} rows={rows} total={cases.length} /><p className="wg-note" data-screen>A filled dot is a vote against, an open dot is not. {cases.length > MOST_ROWS && `The first ${MOST_ROWS} of ${count(cases.length)} are listed.`}</p></>;
}
