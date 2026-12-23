import { pagePath } from "../../case_studies/caseStudies";
import { useEngagements } from "../engagementApi";
import { goalText } from "../engagements";
import { send, type useReportChange } from "./api";
import type { Report } from "./reports";

/** The case studies of a report, each as its own page allows it to be shown. */
export function CasePicks({ report, change, mayChange }: { report: Report; change: ReturnType<typeof useReportChange>; mayChange: boolean }) {
  const open = useEngagements("open").data ?? [];
  const closed = useEngagements("closed").data ?? [];
  const picked = report.case_studies.map((c) => c.engagement_id);
  const engagements = [...open, ...closed].sort((a, b) => a.company.localeCompare(b.company));
  const others = engagements.filter((e) => !picked.includes(e.engagement_id));
  const points = report.open_points.filter((p) => p.section === "case_studies");
  const store = (ids: string[]) => change.mutate(() => send.change(report, { case_studies: ids.map((engagement_id) => ({ engagement_id })) }));
  return (
    <section>
      <h3>Case studies</h3>
      {report.kind === "icswg" && mayChange && <p className="muted">The questionnaire asks for three: a clear outcome, work with other investors, and an escalation.</p>}
      {points.map((p) => <p key={p.question} className="dk-amber">{p.question}</p>)}
      {picked.length === 0 && <p className="muted">None picked.</p>}
      {picked.length > 0 && (
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Shown as</th><th scope="col">Goal</th><th scope="col">Version</th><th scope="col">State</th>{mayChange && <th aria-label="Action" />}</tr></thead>
          <tbody>
            {report.case_studies.map((c) => {
              const engagement = engagements.find((e) => e.engagement_id === c.engagement_id);
              return (
                <tr key={c.engagement_id}>
                  <td><a href={pagePath(c.company_id, c.engagement_id)}>{c.company}</a></td><td className="dk-of">{engagement ? goalText(engagement) : "—"}</td><td>{c.version}</td>
                  <td>{c.released ? "Released" : <span className="dk-amber">Not released</span>}</td>
                  {mayChange && <td className="r"><button type="button" className="wg-button" aria-label={`Remove the case study of ${engagement?.company ?? c.company}`} disabled={change.isPending} onClick={() => store(picked.filter((id) => id !== c.engagement_id))}>Remove</button></td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {mayChange && others.length > 0 && (
        <select aria-label="Add a case study" value="" disabled={change.isPending} onChange={(e) => store([...picked, e.target.value])}>
          <option value="" disabled>Add a case study</option>
          {others.map((e) => <option key={e.engagement_id} value={e.engagement_id}>{e.company}: {goalText(e)}</option>)}
        </select>
      )}
    </section>
  );
}
