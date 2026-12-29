import { Avatar } from "../../../components/ui/Avatar";
import { dayMonth } from "../../../lib/issuer360";
import { isLate } from "../../data_hub/companies/stewardshipPage";
import { NOT_STARTED, STAGES } from "./engagementList";
import { engagementPath, goalText, type Row } from "./engagements";

/** The open engagements by stage. Nobody moves a card: the stage follows from what is logged with the company. */
export function EngagementBoard({ rows }: { rows: Row[] }) {
  const columns = [NOT_STARTED, ...STAGES].map((stage) => ({ stage, rows: rows.filter((e) => (e.step ?? NOT_STARTED) === stage) }));
  return (
    <div className="dk-board" role="region" aria-label="Engagements by stage" tabIndex={0}>
      {columns.map(({ stage, rows: cards }) => (
        <section key={stage} aria-label={stage}>
          <h3>{stage}<span>{cards.length}</span></h3>
          <ul>
            {cards.map((e) => {
              const due = e.next_step?.due ?? null;
              return (
                <li key={e.engagement_id}>
                  <a href={engagementPath(e.engagement_id)}><b>{e.company}</b><span>{goalText(e)}</span></a>
                  <p><span className={e.no_reply_days !== null || isLate(due) ? "dk-amber" : undefined}>{e.no_reply_days !== null ? `No reply for ${e.no_reply_days} days` : due ? `Due ${dayMonth(due)}` : ""}</span>{e.lead && <span title={`Lead: ${e.lead}`}><Avatar name={e.lead} /><span className="visually-hidden">Lead: {e.lead}</span></span>}</p>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
