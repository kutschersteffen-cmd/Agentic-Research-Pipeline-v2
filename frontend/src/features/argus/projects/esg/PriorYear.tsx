import { SearchList } from "../SearchList";
import { IndicatorSelect, type ViewProps } from "./IndicatorSelect";
import { cellLookup, changeOf, yearsOf, type Company, type Difference } from "../compare";
import { Status, useValuePick, ValueCell } from "../ValueDetail";

/** A bar from zero to the change; every row has the same scale, from the largest fall to the largest rise. */
function ChangeBar({ by, least, most }: { by: number; least: number; most: number }) {
  const range = most - least || 1;
  return (
    <span className="aprj-diff" aria-hidden="true">
      <i style={{ left: `${(100 * (Math.min(by, 0) - least)) / range}%`, width: `${(100 * Math.abs(by)) / range}%` }} />
      <b style={{ left: `${(-100 * least) / range}%` }} />
    </span>
  );
}

interface Row { company: Company; change: Difference | null }
const byChange = (a: Row, b: Row) => (b.change?.by ?? -Infinity) - (a.change?.by ?? -Infinity) || 0;

/** Results, view Prior year: one indicator, a row per company with its newest years and the change between the newest two. */
export function PriorYear({ project, matrix, field, go, companyHref }: ViewProps) {
  const values = useValuePick(project, matrix);
  const at = cellLookup(matrix);
  const years = yearsOf(matrix, field.field_id).slice(0, project.setup.prior_years + 1);
  const newest = years[0];
  const rows: Row[] = matrix.companies
    .map((company) => ({ company, change: changeOf(at(company.company_id, field.field_id, newest), at(company.company_id, field.field_id, newest - 1)) }))
    .sort(byChange);
  const changes = rows.flatMap((r) => (r.change ? [r.change.by] : []));
  const least = Math.min(0, ...changes), most = Math.max(0, ...changes);
  const wideFrom = 2; // a phone shows the newest two years
  return (
    <>
      <div className="aprj-results-head">
        <IndicatorSelect matrix={matrix} field={field} go={go} />
        {newest && <p className="muted aprj-year">{changes.length} of {rows.length} companies have approved values for {newest} and {newest - 1}</p>}
      </div>
      {!newest && <p className="scr-empty">No company has a value for this indicator yet.</p>}
      {newest && (
        <SearchList label="Companies" items={rows} text={(r) => r.company.name}>
          {(shown) => (
            <table className="plain-table aprj-compared">
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  {years.map((y, i) => <th key={y} scope="col" className={i < wideFrom ? "aprj-num" : "aprj-num aprj-wide-only"}>{y}</th>)}
                  <th scope="col" className="aprj-num">Change</th>
                  <th scope="col" className="aprj-wide-only"><span className="visually-hidden">Change as a bar</span></th>
                  <th scope="col" className="aprj-wide-only">Status</th>
                </tr>
              </thead>
              <tbody>
                {shown.map(({ company, change }) => (
                  <tr key={company.company_id}>
                    <th scope="row"><a href={companyHref(company)}>{company.name}</a></th>
                    {years.map((year, i) => <ValueCell key={year} cell={at(company.company_id, field.field_id, year)} on={values} className={i < wideFrom ? "" : "aprj-wide-only"} />)}
                    <td className="mono aprj-num">{change?.text ?? "–"}</td>
                    <td className="aprj-wide-only">{change && <ChangeBar by={change.by} least={least} most={most} />}</td>
                    <td className="aprj-wide-only"><Status cell={at(company.company_id, field.field_id, newest)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SearchList>
      )}
    </>
  );
}
