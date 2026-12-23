import { useListSearch } from "../../../../lib/useListSearch";
import { dayMonth } from "../../../../lib/issuer360";
import { DataTable, type Row } from "../../voting/DataTable";
import { themeName } from "../engagementList";
import { useThemeNames } from "../standardsApi";
import { percent, plural, type Behind, type Company, type Emitter, type Engagement } from "./content";

/** What a mark of a chart counts: the companies of the list, the engagements and the emissions. */
export function BehindPanel({ behind: { companies, engagements, emitters } }: { behind: Behind }) {
  return (
    <div className="fg-behind">
      {companies && <Companies companies={companies} />}
      <Engagements engagements={engagements} />
      {emitters && <Emitters emitters={emitters} />}
    </div>
  );
}

const byName = <T extends { name: string }>(rows: T[]) => [...rows].sort((a, b) => a.name.localeCompare(b.name));

function Companies({ companies }: { companies: Company[] }) {
  const engaged = companies.filter((c) => c.state === "engaged").length;
  const { shown, search } = useListSearch(byName(companies), (c) => c.name, "Search companies");
  const state = (c: Company) => (c.engaged_on ? `Since ${dayMonth(c.engaged_on)}` : c.state === "written" ? "Written, no reply" : "Not yet");
  return (
    <Listed heading={`${engaged} of ${plural(companies.length, "company", "companies")} on the list engaged`} search={search} columns={["Company", "Engaged"]}
      rows={shown.map((c) => ({ key: c.company_uuid, cells: [c.name, state(c)] }))} />
  );
}

function Engagements({ engagements }: { engagements: Engagement[] }) {
  const names = useThemeNames();
  const { shown, search } = useListSearch(engagements, (e) => `${e.company} ${themeName(e.theme_id, names)}`, "Search engagements");
  return (
    <Listed heading={plural(engagements.length, "engagement")} search={search} columns={["Company", "Theme", "Since"]}
      rows={shown.map((e) => ({ key: e.engagement_id, cells: [<a href={`#/engagements/${encodeURIComponent(e.engagement_id)}`}>{e.company}</a>, themeName(e.theme_id, names), dayMonth(e.answered_on)] }))} />
  );
}

function Emitters({ emitters }: { emitters: Emitter[] }) {
  const { shown, search } = useListSearch(emitters, (c) => c.name, "Search by company");
  return (
    <Listed heading="Financed emissions" search={search} columns={["Company", "Of total", "Transition"]} numbers={[1]}
      rows={shown.map((c) => ({ key: c.company_uuid, cells: [c.name, percent(c.share_pct), c.since ? `Since ${dayMonth(c.since)}` : "Not yet"] }))} />
  );
}

function Listed({ heading, search, columns, numbers = [], rows }: { heading: string; search: React.ReactNode; columns: string[]; numbers?: number[]; rows: Row[] }) {
  return (
    <section aria-label={heading}>
      <h3>{heading}</h3>
      {search}
      {rows.length > 0 && <DataTable label={heading} columns={columns.map((name, i) => ({ name, number: numbers.includes(i) }))} rows={rows} />}
    </section>
  );
}
