import { useState } from "react";
import { useListSearch } from "../../../../lib/useListSearch";
import { pagePath } from "../../case_studies/caseStudies";
import { useEngagements } from "../engagementApi";
import { goalText, RESULTS, type Row } from "../engagements";
import { send, type useReportChange } from "./api";
import type { Report } from "./reports";
import { Icon } from "../../../../components/Icon";

type OthersProps = { engagements: Row[]; pending: boolean; onAdd: (id: string) => void; onDone: () => void };

/** The engagements whose case study can be added, by company. */
function Others({ engagements, pending, onAdd, onDone }: OthersProps) {
  const { shown, search } = useListSearch(engagements, (e) => `${e.company} ${e.theme} ${goalText(e)}`, "Search engagements");
  return (
    <div className="dk-others">
      {search}
      <div className={engagements.length > 10 ? "scroll-box" : undefined}>
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Company</th><th scope="col">Theme</th><th scope="col">Goal</th><th scope="col">State</th><th aria-label="Action" /></tr></thead>
          <tbody>
            {shown.map((e) => (
              <tr key={e.engagement_id}>
                <td>{e.company}</td><td>{e.theme}</td><td className="dk-of">{goalText(e)}</td><td>{e.result ? RESULTS[e.result] : e.step ?? "Open"}</td>
                <td className="r"><button type="button" className="wg-button" aria-label={`Add the case study of ${e.company}, ${e.theme}`} disabled={pending} onClick={() => onAdd(e.engagement_id)}><Icon name="Add" />Add</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" className="wg-button" onClick={onDone}>Done</button>
    </div>
  );
}

/** The case studies of a report, each as its own page allows it to be shown. */
export function CasePicks({ report, change, mayChange }: { report: Report; change: ReturnType<typeof useReportChange>; mayChange: boolean }) {
  const open = useEngagements("open").data ?? [];
  const closed = useEngagements("closed").data ?? [];
  const [adding, setAdding] = useState(false);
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
                  {mayChange && <td className="r"><button type="button" className="wg-button" aria-label={`Remove the case study of ${engagement?.company ?? c.company}`} disabled={change.isPending} onClick={() => store(picked.filter((id) => id !== c.engagement_id))}><Icon name="Remove" />Remove</button></td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {mayChange && others.length > 0 && !adding && <button type="button" className="wg-button" onClick={() => setAdding(true)}><Icon name="Add" />Add a case study</button>}
      {mayChange && adding && <Others engagements={others} pending={change.isPending} onAdd={(id) => store([...picked, id])} onDone={() => setAdding(false)} />}
    </section>
  );
}
