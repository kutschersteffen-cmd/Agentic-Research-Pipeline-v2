import { useMemo } from "react";
import type { Project, ProjectMatrix } from "../../../../types";
import { CompanyCell } from "../../../../components/ui/CompanyLogo";
import { SearchList } from "../SearchList";
import { cellLookup, changeOf, sectorOf, type Field } from "../compare";
import { Status, useValuePick, Value, ValueCell } from "../ValueDetail";

/** `#/argus/projects/<id>/results/<company id>`: every indicator of one company in its newest year, beside the year before and the sector. */
export function CompanyValues({ project, matrix, companyId, backHref }: { project: Project; matrix: ProjectMatrix; companyId: string; backHref: string }) {
  const values = useValuePick(project, matrix);
  const company = matrix.companies.find((c) => c.company_id === companyId);
  const rows = useMemo(() => {
    const at = cellLookup(matrix);
    return matrix.fields.map((field: Field) => {
      const years = matrix.years.filter((y) => at(companyId, field.field_id, y));
      const year: number | undefined = years.find((y) => y <= new Date().getFullYear()) ?? years[0]; // a target for a coming year only where nothing is reported
      if (!year) return { field, year, cell: undefined, prior: undefined, sector: undefined };
      const sector = sectorOf(matrix, field, year, companyId);
      return { field, year, cell: at(companyId, field.field_id, year), prior: at(companyId, field.field_id, year - 1), sector };
    });
  }, [matrix, companyId]);
  if (!company) return <p className="scr-empty">This company is not in the project. <a href={backHref}>All companies</a></p>;
  return (
    <div className="aprj-body">
      <p className="aprj-back"><a href={backHref}>← All companies</a> <CompanyCell company={companyId} name={company.name}><strong>{company.name}</strong></CompanyCell> <span className="muted">{company.sector ?? "No sector"}</span></p>
      <SearchList label="Indicators" items={rows} text={(r) => r.field.name}>
        {(shown) => (
          <table className="plain-table aprj-compared">
            <thead>
              <tr>
                <th scope="col">Indicator</th>
                <th scope="col" className="aprj-num">Year</th>
                <th scope="col" className="aprj-num">Value</th>
                <th scope="col" className="aprj-num aprj-wide-only">Year before</th>
                <th scope="col" className="aprj-num aprj-wide-only">Change</th>
                <th scope="col" className="aprj-num aprj-wide-only">Sector median</th>
                <th scope="col" className="aprj-wide-only">Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map(({ field, year, cell, prior, sector }) => (
                <tr key={field.field_id}>
                  <th scope="row">{field.name}</th>
                  <td className="mono aprj-num">{year ?? "–"}</td>
                  <ValueCell cell={cell} on={values} />
                  <td className="aprj-num aprj-wide-only"><Value cell={prior} /></td>
                  <td className="mono aprj-num aprj-wide-only">{changeOf(matrix, cell, prior)?.text ?? "–"}</td>
                  <td className="aprj-num aprj-wide-only">{sector?.median != null ? <Value cell={{ value: sector.median, unit: sector.unit, status: "calculated" }} /> : "–"}</td>
                  <td className="aprj-wide-only"><Status cell={cell} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SearchList>
    </div>
  );
}
