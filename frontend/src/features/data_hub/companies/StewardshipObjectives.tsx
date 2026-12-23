import { dayMonth } from "../../../lib/issuer360";
import { byNewestContact, dueText, isLate, withoutObjective, type Engagement, type Page, type ThemeWithoutObjective } from "./stewardshipPage";

function Due({ date }: { date: string }) {
  return <span className={isLate(date) ? "st-late" : "muted"}>{dueText(date)}</span>;
}

/** The five steps with the day each was reached; the ones still to come are rings. */
export function Steps({ engagement: e }: { engagement: Pick<Engagement, "steps"> & { step: string | null } }) {
  const at = e.steps.findIndex((s) => s.name === e.step);
  return (
    <ol className="st-steps" aria-label="Steps">
      {e.steps.map((s, i) => (
        <li key={s.name} data-done={i <= at || undefined} aria-current={i === at ? "step" : undefined}>
          <b>{s.name}</b>{s.date && i <= at && <span>{dayMonth(s.date)}</span>}
        </li>
      ))}
    </ol>
  );
}

function Next({ engagement: e }: { engagement: Engagement }) {
  return (
    <div className="st-next">
      <p><span className="muted">Next step</span>{e.next_step ? <><b>{e.next_step.text}</b>{e.next_step.due && <Due date={e.next_step.due} />}</> : <span>None set</span>}</p>
      {e.promises.map((p) => (
        <p key={p.commitment_id}><span className="muted">{p.made_at ? `Promised on ${dayMonth(p.made_at)}` : "Promised"}</span><b>{p.text}</b>{p.due && <Due date={p.due} />}</p>
      ))}
    </div>
  );
}

const Theme = ({ name, color }: { name: string; color: string }) => <h3><i className="st-dot" style={{ background: color }} />{name}</h3>;

function Block({ engagement: e, color }: { engagement: Engagement; color: string }) {
  return (
    <article className="st-objective">
      <div className="wb-title"><Theme name={e.theme} color={color} /><a href={`#/stewardiq/reports/case-studies/${encodeURIComponent(e.company_id)}/${encodeURIComponent(e.engagement_id)}`}>Case study</a></div>
      {e.objectives.map((o) => (
        <div key={o.objective_id}>
          <p className="st-goal">{o.description ?? "No text stored"}</p>
          <p className="st-facts">
            <b>{o.target_date ? `Target date: ${dayMonth(o.target_date)}` : "No target date"}</b>
            {o.measured_by && <span>Measured by: {o.measured_by}</span>}
            {e.lead && <span>Lead: {e.lead}</span>}
          </p>
        </div>
      ))}
      <div className="st-progress"><Steps engagement={e} /><Next engagement={e} /></div>
    </article>
  );
}

type Props = { page: Page; colorOf: (theme: string) => string; onSetObjective?: (line: ThemeWithoutObjective) => void };

/** Every active objective under its theme, then the themes that still have none. */
export function StewardshipObjectives({ page, colorOf, onSetObjective }: Props) {
  const active = byNewestContact(page).filter((e) => e.objectives.length > 0);
  const missing = withoutObjective(page);
  const count = active.reduce((n, e) => n + e.objectives.length, 0);
  return (
    <section className="wb-section">
      <h2>Active objectives{count > 0 && `, ${count}`}</h2>
      {active.length + missing.length === 0 && <p className="muted">None yet.</p>}
      {active.map((e) => <Block key={e.engagement_id} engagement={e} color={colorOf(e.theme)} />)}
      {missing.map((line) => (
        <div key={line.theme} className="st-objective st-missing">
          <Theme name={line.theme} color={colorOf(line.theme)} />
          <span className="muted">No objective yet</span>
          {onSetObjective && <button type="button" className="secondary" onClick={() => onSetObjective(line)}>Set objective</button>}
        </div>
      ))}
    </section>
  );
}
