import { Icon } from "../../../components/Icon";
import { detailOf } from "../../../lib/board";
import { useEngagements } from "../desk/engagementApi";
import { MarkAsSent } from "../desk/LetterParts";
import { drafts, useAllDrafts, useDraftChange } from "../desk/lettersApi";
import { GAP } from "../../../lib/gap";

/** Letters that a second person approved and that belong to no engagement: nothing else shows them, so the day they were sent is entered here.
 * A letter of an engagement is marked as sent on the engagement. */
export function ApprovedLetters() {
  const all = useAllDrafts();
  const open = useEngagements("open");
  const closed = useEngagements("closed");
  const change = useDraftChange();
  if (!all.data || !open.data || !closed.data) return null;
  const engagements = new Set([...open.data, ...closed.data].map((e) => e.engagement_id));
  const loose = all.data.filter((d) => d.status === "approved" && !engagements.has(d.issue_id));
  if (loose.length === 0) return null;
  return (
    <section className="rq-approved" aria-label="Approved letters">
      <h2><Icon name="Letter" />Approved, to be sent</h2>
      {loose.map((d) => (
        <div key={d.draft_id} className="rq-approved-row">
          <span>{d.company}<small className="muted">{GAP}approved by {d.approved_by ?? "a second person"}</small></span>
          <MarkAsSent pending={change.isPending} onSent={(day) => change.mutate(() => drafts.sent(d.draft_id, day))} />
        </div>
      ))}
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
    </section>
  );
}
