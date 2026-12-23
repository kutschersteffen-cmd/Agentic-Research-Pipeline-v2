import { useSearchParams } from "react-router-dom";
import { dayMonth } from "../../../../lib/issuer360";
import { useListSearch } from "../../../../lib/useListSearch";
import { DataTable } from "../../voting/DataTable";
import { useListYears } from "../api";
import { Frame, Waiting } from "../DeskPage";
import { emissions as tonnes, millions, yearOf, yearsToPick } from "../engagementList";
import { useFigures } from "./api";
import { FIRST_YEAR, percent, plural, type Figures } from "./content";
import { FigureBoard } from "./FigureBoard";

/** Every year with a list, and every year since the first with figures; the newest first. */
export const figureYears = (stored: number[], open: number): number[] => {
  const picked = yearsToPick(stored, open);
  return [...new Set([...picked, ...Array.from({ length: picked[0] - FIRST_YEAR + 1 }, (_, i) => FIRST_YEAR + i)])].sort((a, b) => b - a);
};

/** `#/stewardiq/reports/figures[/companies]?year=` (spec engagement-desk, slice 3). */
export function FiguresPage({ view }: { view?: string }) {
  const [params, setParams] = useSearchParams();
  const year = yearOf(params.get("year"));
  const stored = useListYears().data ?? [];
  if (view === "companies") return <EmissionsByCompany year={year} from={params.get("from")} />;
  const onYear = (next: number) => setParams((now) => { const to = new URLSearchParams(now); to.set("year", String(next)); return to; });
  return (
    <Frame title="Reports">
      <nav className="dk-tabs" aria-label="Reports">
        <a href="#/stewardiq/reports/figures" aria-current="page">Figures</a>
        <a href="#/stewardship/reporting">Standard reports</a>
      </nav>
      <FigureBoard place="reports" year={year} years={figureYears(stored.map((y) => y.year), year)} onYear={onYear} />
    </Frame>
  );
}

/** What stands behind the covered financed emissions: every held company with a value. */
function EmissionsByCompany({ year, from }: { year: number; from: string | null }) {
  const query = useFigures([year]);
  const emissions = query.figures?.[0].emissions;
  const back = from === "companies" ? { href: `#/stewardiq/companies?view=charts&year=${year}`, name: "Charts" } : { href: `#/stewardiq/reports/figures?year=${year}`, name: "Figures" };
  return (
    <Frame title="Financed emissions by company">
      <p className="dk-back"><a href={back.href}>{`${back.name} ${year}`}</a></p>
      <Waiting query={query} />
      {emissions === null && <p>You may not see holdings.</p>}
      {emissions && <Emitters emissions={emissions} />}
    </Frame>
  );
}

function Emitters({ emissions }: { emissions: NonNullable<Figures["emissions"]> }) {
  const { companies, total_t, coverage_pct, as_of, without_value, points } = emissions;
  const { shown, search } = useListSearch(companies, (c) => `${c.name} ${c.sector} ${c.region}`, "Search companies");
  const covered = companies.reduce((t, c) => t + (c.since ? c.financed_t : 0), 0);
  if (total_t === null) return <p>No holdings with an emission value. <a href="#/portfolios">Open Portfolios</a></p>;
  return (
    <>
      <p><b>{`${tonnes(covered)} of ${tonnes(total_t)} CO2e are under Transition engagement, ${percent(points.at(-1)?.covered_pct ?? 0)}.`}</b></p>
      <p className="muted">{`Held value ÷ company value (EVIC) × emissions, Scope 1 + 2. Holdings of ${dayMonth(as_of)}, with values for ${percent(coverage_pct ?? 0)} of the volume.`}</p>
      {search}
      <DataTable label="Financed emissions by company" columns={[["Company", 22], ["Sector", 14], ["Region", 13], ["Held, €m", 9], ["Financed emissions", 16], ["Of total", 8], ["Transition engagement", 18]].map(([name, width], i) => ({ name: String(name), width: Number(width), number: i > 2 && i < 6 }))}
        rows={shown.map((c) => ({ key: c.company_uuid, cells: [c.name, c.sector, c.region, millions(c.held_eur), tonnes(c.financed_t), percent(c.share_pct), c.since ? `Since ${dayMonth(c.since)}` : "Not yet"] }))} />
      <p className="muted">{without_value > 0 && `${plural(without_value, "held company has", "held companies have")} no emission value and ${without_value === 1 ? "is" : "are"} left out. `}<a href="#/portfolios">Open Portfolios</a></p>
    </>
  );
}
