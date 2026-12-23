import { useSearchParams } from "react-router-dom";
import { dayMonth } from "../../../../lib/issuer360";
import { useListSearch } from "../../../../lib/useListSearch";
import { useMe } from "../../../../lib/reviewer";
import { isLate } from "../../../data_hub/companies/stewardshipPage";
import { yearOf } from "../engagementList";
import { KINDS, newReportPath, reportPath, stateText, YEARLY, type Line } from "./reports";

/** The reports of one year, and the yearly ones nobody has started. */
export function ReportList({ reports }: { reports: Line[] }) {
  const [params, setParams] = useSearchParams();
  const mayChange = useMe()?.role !== "viewer";
  const year = yearOf(params.get("year"));
  const years = [...new Set([yearOf(null), yearOf(null) - 1, year, ...reports.map((r) => r.year)])].sort((a, b) => b - a);
  const inYear = reports.filter((r) => r.year === year);
  const { shown, search } = useListSearch(inYear, (r) => `${r.title} ${r.audience}`, "Search reports");
  const missing = YEARLY.filter((kind) => !inYear.some((r) => r.kind === kind));
  return (
    <>
      <div className="pf-filters dk-bar">
        <select aria-label="Year" value={year} onChange={(e) => setParams({ year: e.target.value })}>{years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
        {mayChange && <span className="pf-end"><a className="wg-button" href={newReportPath(year)}>New report</a></span>}
      </div>
      {search}
      <div className={inYear.length > 10 ? "scroll-box" : undefined}>
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Report</th><th scope="col">For</th><th scope="col">Due</th><th scope="col">State</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.id}>
                <td><a href={reportPath(r.id)}>{r.title}</a></td>
                <td className="dk-of">{r.audience}</td>
                <td className="dk-day">{r.due ? <span className={r.state !== "approved" && isLate(r.due) ? "dk-amber" : undefined}>{dayMonth(r.due)}</span> : "—"}</td>
                <td><span className={r.open_points ? "dk-amber" : undefined}>{stateText(r)}</span></td>
              </tr>
            ))}
            {missing.map((kind) => (
              <tr key={kind}><td>{mayChange ? <a href={newReportPath(year, kind)}>{KINDS[kind]} {year}</a> : `${KINDS[kind]} ${year}`}</td><td className="dk-of" /><td className="dk-day">—</td><td className="muted">Not started</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <section className="dk-more" aria-labelledby="dk-more">
        <h2 id="dk-more">More</h2>
        <ul>
          <li><a href="#/reports">Standard reports</a><small>Stewardship, voting season, company and project results as a file</small></li>
          <li><a href="#/stewardship/reporting">Layer A and B</a><small>The engagement ledger and the framework reports</small></li>
        </ul>
      </section>
    </>
  );
}
