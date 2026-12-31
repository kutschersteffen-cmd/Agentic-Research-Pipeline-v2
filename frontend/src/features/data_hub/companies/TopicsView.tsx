import { Icon } from "../../../components/Icon";
import type { ReactNode } from "react";
import { dayMonth } from "../../../lib/issuer360";
import { stageText } from "../../stewardiq/desk/engagements";
import { commitmentText, missedBy, missingTopics, overdueCount, topicsOf, type Commitment, type Escalation } from "./company360";
import { meetingTypeName } from "./companyStewardship";
import { Steps } from "./EngagementSteps";
import { contactPath, dueText, isLate, kindText, titleOf, type Contact, type Engagement, type Page, type ThemeWithoutObjective } from "./stewardshipPage";
import { GAP } from "../../../lib/gap";

const Row = ({ label, children }: { label: string; children: ReactNode }) => <div className="c3-row"><dt>{label}</dt><dd>{children}</dd></div>;
const Amber = ({ children }: { children: ReactNode }) => <b className="st-late">{children}</b>;

function SetObjective({ line, onSet }: { line: ThemeWithoutObjective; onSet?: (line: ThemeWithoutObjective) => void }) {
  return <>{" "}{onSet && <button type="button" className="secondary" onClick={() => onSet(line)}>Set objective</button>}</>;
}

function Goals({ e, onSet }: { e: Engagement; onSet?: (line: ThemeWithoutObjective) => void }) {
  if (e.objectives.length === 0) return <Row label="Goal"><span className="muted">No objective yet</span><SetObjective line={{ theme: e.theme, engagementId: e.engagement_id }} onSet={onSet} /></Row>;
  return (
    <>
      {e.objectives.map((o) => (
        <div key={o.objective_id} className="c3-goal">
          <Row label="Goal"><span className="c3-goal-text">{o.description ?? "No text stored"}</span></Row>
          <Row label="Target date">
            {o.target_date ? <>{dayMonth(o.target_date)}{e.step === "Delivered" ? <>{GAP}<b>Verified</b></> : isLate(o.target_date) && <>{GAP}<Amber>{missedBy(o.target_date)}</Amber></>}</> : <span className="muted">No target date</span>}
          </Row>
          {o.measured_by && <Row label="Measured by">{o.measured_by}</Row>}
        </div>
      ))}
    </>
  );
}

/** One entry of a list: the date in its own column, the text beside it, the status word at the right. */
const Entry = ({ date, aside, children }: { date: string | null; aside?: ReactNode; children: ReactNode }) => (
  <li className="c3-entry"><span className="c3-edate">{date ? dayMonth(date) : ""}</span><div>{children}</div>{aside && <span className="c3-eside">{aside}</span>}</li>
);

function Commitments({ items }: { items: Commitment[] }) {
  if (!items.length) return <span className="muted">None yet</span>;
  return (
    <ul className="c3-plain">
      {items.map((c) => (
        <Entry key={c.commitment_id} date={c.made_at} aside={c.status === "open" && c.due && isLate(c.due) ? <Amber>{commitmentText(c)}</Amber> : commitmentText(c)}>{c.text}</Entry>
      ))}
    </ul>
  );
}

function Log({ entries }: { entries: Escalation[] }) {
  if (!entries.length) return <span className="muted">No escalation.</span>;
  return (
    <ul className="c3-plain">
      {[...entries].reverse().map((x, n) => (
        <Entry key={n} date={x.at}>
          <b>{stageText(x.step)}</b>{x.reason && <span>{GAP}{x.reason}</span>}
          {(x.owner || x.meeting) && (
            <div className="muted">
              {[x.owner && `Owner ${x.owner}`, x.meeting && `${meetingTypeName(x.meeting.meeting_type)}${x.meeting.date ? `, ${dayMonth(x.meeting.date)}` : ""}`].filter(Boolean).join(GAP)}
            </div>
          )}
        </Entry>
      ))}
    </ul>
  );
}

function Contacts({ contacts, companyRef }: { contacts: Contact[]; companyRef: string }) {
  if (!contacts.length) return <span className="muted">None yet</span>;
  const list = (
    <ul className="c3-plain">
      {contacts.map((c) => (
        <Entry key={c.contact_id} date={c.date} aside={<span className="muted">{kindText(c)}{c.logged_by && `, ${c.logged_by}`}</span>}>
          <a href={contactPath(companyRef, c.contact_id)}>{titleOf(c)}</a>
        </Entry>
      ))}
    </ul>
  );
  return contacts.length > 10 ? <div className="scroll-box c3-items" tabIndex={0} role="region" aria-label="Contacts of the topic">{list}</div> : list;
}

type Actions = { onSetObjective?: (line: ThemeWithoutObjective) => void; onEscalate?: (e: Engagement) => void };

function Topic({ e, contacts, companyRef, onSet, onEscalate }: { e: Engagement; contacts: Contact[]; companyRef: string; onSet?: Actions["onSetObjective"]; onEscalate?: Actions["onEscalate"] }) {
  const next = e.next_step;
  const mayEscalate = onEscalate && e.purpose !== "information" && e.escalation_stage !== "public_statement";
  return (
    <article className="c3-topic" aria-label={e.theme}>
      <header className="wb-title">
        <h3>{e.theme}</h3>
        <span className="muted">{[e.started_at && `Opened ${dayMonth(e.started_at)}`, e.lead && `Lead ${e.lead}`].filter(Boolean).join(GAP)}</span>
        {mayEscalate && <button type="button" className={overdueCount(e) > 0 ? "co-primary" : "secondary"} onClick={() => onEscalate(e)}><Icon name="Escalation" />Document escalation</button>}
        <a href={`#/stewardiq/reports/case-studies/${encodeURIComponent(e.company_id)}/${encodeURIComponent(e.engagement_id)}`}>Case study</a>
      </header>
      <dl className="c3-rows">
        <Goals e={e} onSet={onSet} />
        <Row label="Milestone stage"><Steps engagement={e} /></Row>
        <Row label="Escalation level">{stageText(e.escalation_stage)}</Row>
        <Row label="Next step">{next ? <>{next.text}{next.due && <>{GAP}{isLate(next.due) ? <Amber>{dueText(next.due)}</Amber> : <span className="muted">{dueText(next.due)}</span>}</>}</> : <span className="muted">None set</span>}</Row>
        <Row label="Company commitments"><Commitments items={e.commitments} /></Row>
        <Row label="Escalation log"><Log entries={e.escalation} /></Row>
        <Row label="Contacts"><Contacts contacts={contacts} companyRef={companyRef} /></Row>
      </dl>
    </article>
  );
}

type Props = Actions & { page: Page; companyRef: string };

/** One block per open topic, those with something overdue first; then the themes of this year's list nobody works on. */
export function TopicsView({ page, companyRef, onSetObjective, onEscalate }: Props) {
  const topics = topicsOf(page);
  const missing = missingTopics(page);
  return (
    <section aria-label="Topics, targets & escalations">
      {topics.length + missing.length === 0 && <p className="muted">No open topic.</p>}
      {topics.map((e) => <Topic key={e.engagement_id} e={e} companyRef={companyRef} onSet={onSetObjective} onEscalate={onEscalate} contacts={page.contacts.filter((c) => c.engagement_id === e.engagement_id)} />)}
      {missing.map((p) => (
        <div key={p.programme_id} className="c3-topic c3-missing">
          <h3>{p.label}</h3>
          <span className="muted">No objective yet</span><SetObjective line={{ theme: p.label }} onSet={onSetObjective} />
        </div>
      ))}
    </section>
  );
}
