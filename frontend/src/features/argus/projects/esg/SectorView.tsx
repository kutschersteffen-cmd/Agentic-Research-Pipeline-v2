import { useMemo } from "react";
import { SearchList } from "../SearchList";
import { IndicatorSelect, type ViewProps } from "./IndicatorSelect";
import { sectorGroups, TOO_FEW, yearsOf, type SectorGroup, type SectorRow } from "../compare";
import { Status, useValuePick, Value, ValueCell } from "../ValueDetail";

type Scale = (value: number) => number;
/** From zero to the largest value of the sector in percent of the bar's room; a percentage always runs to 100. */
function scaleOf(group: SectorGroup): Scale {
  const values = group.rows.flatMap((r) => barValue(r, group) ?? []);
  const least = Math.min(0, ...values), most = Math.max(group.unit === "%" ? 100 : 0, ...values);
  const range = most - least || 1;
  return (value) => (100 * (value - least)) / range;
}
/** Every number in the sector's unit has a bar, also one that is still open. */
const barValue = ({ cell }: SectorRow, group: SectorGroup) => (typeof cell?.value === "number" && cell.unit === group.unit ? cell.value : null);

function ValueBar({ row, group, at }: { row: SectorRow; group: SectorGroup; at: Scale }) {
  const number = barValue(row, group);
  if (number === null) return null;
  const value = at(number), zero = at(0);
  return (
    <span className="aprj-diff" aria-hidden="true">
      <i data-kind={row.cell!.status === "needs_you" ? "open" : row.counted ? "approved" : "none"} style={{ left: `${Math.min(value, zero)}%`, width: `${Math.abs(value - zero)}%` }} />
      {group.median !== null && <b style={{ left: `${at(group.median)}%` }} />}
    </span>
  );
}

function GroupHead({ group }: { group: SectorGroup }) {
  return (
    <tr className="aprj-group">
      <th scope="rowgroup" colSpan={5}>
        <strong>{group.sector}</strong>{" "}
        <span className="muted">
          {group.median === null ? TOO_FEW : <>median <Value cell={{ value: group.median, unit: group.unit, status: "calculated" }} />, {group.counted} of {group.rows.length} companies count</>}
        </span>
      </th>
    </tr>
  );
}

/** Results, view Sector: one indicator and year, the companies of each sector beside its median (the line in the bars). */
export function SectorView({ project, matrix, field, year: asked, go, companyHref }: ViewProps) {
  const values = useValuePick(project, matrix);
  const years = yearsOf(matrix, field.field_id);
  const year = [asked, matrix.default_year].find((y) => y !== null && years.includes(y)) ?? years[0];
  const groups = useMemo(() => (year ? sectorGroups(matrix, field, year) : []), [matrix, field, year]);
  return (
    <>
      <div className="aprj-results-head">
        <IndicatorSelect matrix={matrix} field={field} go={go} />
        {year && (
          <label className="aprj-sector">
            <span className="muted">Year</span>
            <select value={year} onChange={(e) => go({ year: e.target.value })}>{years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
          </label>
        )}
        {year && <p className="muted aprj-year">Open values and values in another unit do not count.</p>}
      </div>
      {!year && <p className="scr-empty">No company has a value for this indicator yet.</p>}
      {year && (
        <SearchList label="Companies" items={groups.flatMap((g) => g.rows)} text={(r) => r.company.name}>
          {(shown) => (
            <table className="plain-table aprj-compared">
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  <th scope="col" className="aprj-wide-only"><span className="visually-hidden">Value as a bar</span></th>
                  <th scope="col" className="aprj-num">{year}</th>
                  <th scope="col" className="aprj-num">Against median</th>
                  <th scope="col" className="aprj-wide-only">Status</th>
                </tr>
              </thead>
              {groups.map((group) => {
                const rows = group.rows.filter((r) => shown.includes(r));
                const scale = scaleOf(group);
                return rows.length > 0 && (
                  <tbody key={group.sector}>
                    <GroupHead group={group} />
                    {rows.map((row) => (
                      <tr key={row.company.company_id}>
                        <th scope="row"><a href={companyHref(row.company)}>{row.company.name}</a></th>
                        <td className="aprj-wide-only"><ValueBar row={row} group={group} at={scale} /></td>
                        <ValueCell cell={row.cell} on={values} />
                        <td className="mono aprj-num">{row.against?.text ?? "–"}</td>
                        <td className="aprj-wide-only"><Status cell={row.cell} /></td>
                      </tr>
                    ))}
                  </tbody>
                );
              })}
            </table>
          )}
        </SearchList>
      )}
    </>
  );
}
