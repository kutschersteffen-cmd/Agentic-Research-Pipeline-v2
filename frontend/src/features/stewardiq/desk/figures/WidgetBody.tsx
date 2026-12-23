import { memo, useMemo } from "react";
import { ChartPlace, WidgetChart } from "../../../../components/charts/widget/WidgetChart";
import { DataTable } from "../../voting/DataTable";
import { dayMonth } from "../../../../lib/issuer360";
import { contentOf, keyFigures, needsHoldings, percent, tableOf, type Figures, type Kind, type Shown } from "./content";
import { EmissionsBands } from "./EmissionsBands";
import type { BoardWidget } from "./useDraft";

/** May the signed-in person see what this widget shows? */
export const isHidden = (kind: Kind, { years }: Shown): boolean => needsHoldings(kind) && !years[0].emissions;

/** What stands in a widget: its chart or its table, and what has to be said about it. */
export const WidgetBody = memo(function WidgetBody({ widget: { kind, table, chart }, shown, values }: { widget: BoardWidget; shown: Shown; values: boolean }) {
  const content = useMemo(() => (kind === "key_figures" ? null : contentOf(kind, shown)), [kind, shown]);
  const [chosen] = shown.years;
  if (!content) return <KeyFigureList year={chosen} />;
  const { figure, note } = content;
  const one = shown.years.length === 1;
  const bands = kind === "emissions" && chart === "line" && one && chosen.emissions;
  return (
    <>
      {table ? <FigureRows content={content} title={figure.title} />
        : bands ? (
          <ChartPlace>
            {(width) => <EmissionsBands emissions={bands} target={chosen.target} year={chosen.year} width={width} values={values} title={figure.title}
              onOpen={shown.onOpen && ((b) => shown.onOpen!({ title: `${b.company.name}, ${chosen.year}`, emitters: [b.company], engagements: chosen.engagements.filter((e) => e.company_uuid === b.company.company_uuid) }))} />}
          </ChartPlace>
        ) : <WidgetChart type={chart} figure={figure} values={values} />}
      {note && <p className="wg-note">{note}</p>}
      {needsHoldings(kind) && chosen.emissions && <EmissionsNote year={chosen.year} emissions={chosen.emissions} bands={!table && !!bands} fromList={shown.counts === "list"} />}
    </>
  );
});

function FigureRows({ content, title }: { content: ReturnType<typeof contentOf>; title: string }) {
  const { columns, rows } = tableOf(content);
  return <DataTable label={title} columns={columns.map((name, i) => ({ name, number: i > 0 }))} rows={rows} />;
}

function EmissionsNote({ year, emissions, bands, fromList }: { year: number; bands: boolean; emissions: NonNullable<Figures["emissions"]>; fromList: boolean }) {
  const values = emissions.coverage_pct === null ? "No holdings with an emission value." : `${bands ? "The bands use the holdings of" : "Holdings of"} ${dayMonth(emissions.as_of)}, with values for ${percent(emissions.coverage_pct)} of the volume.`;
  return <p className="wg-note">{values} <a data-screen href={`#/stewardiq/reports/figures/companies?year=${year}${fromList ? "&from=companies" : ""}`}>Companies and calculation</a></p>;
}

function KeyFigureList({ year }: { year: Figures }) {
  return (
    <dl className="fg-key">
      {keyFigures(year).map(({ name, value, hint }) => <div key={name}><dt>{name}</dt><dd>{value}</dd><dd className="fg-hint">{hint}</dd></div>)}
    </dl>
  );
}
