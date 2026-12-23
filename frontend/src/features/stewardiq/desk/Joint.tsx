import { dayMonth } from "../../../lib/issuer360";
import { actions, useEngagementChange } from "./engagementApi";
import type { OnePage } from "./engagements";
import { WhoTakesPart } from "./JointForm";
import { RecordCheck } from "./RecordCheck";

/** The joint engagement on the page: waiting until compliance has checked it, then with the name of the checker. */
export function Joint({ page, joint, mayChange, onChange }: { page: OnePage; joint: NonNullable<OnePage["joint"]>; mayChange: boolean; onChange: () => void }) {
  const save = useEngagementChange(page.engagement_id);
  return (
    <section>
      <h2>Joint engagement</h2>
      {joint.check
        ? <p>Checked by {joint.check.checked_by} on {dayMonth(joint.check.checked_on)}. <span className="muted">{joint.check.note}</span></p>
        : <p><b className="dk-amber">Waiting for compliance</b> <span className="muted">Nothing is shared before that.</span></p>}
      {!joint.check && mayChange && <RecordCheck save="Record the check" onSave={(check) => save.mutate(() => actions.jointCheck(page.engagement_id, check))} pending={save.isPending} error={save.error} />}
      <WhoTakesPart joint={joint} />
      {mayChange && <button type="button" className="wg-button" onClick={onChange}>Change investors</button>}
    </section>
  );
}
