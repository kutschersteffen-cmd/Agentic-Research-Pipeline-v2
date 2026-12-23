import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { today } from "../../data_hub/companies/stewardshipPage";
import { actions, useEngagementChange } from "./engagementApi";
import type { OnePage } from "./engagements";
import { WhoTakesPart } from "./JointForm";
import { useFields } from "./useFields";

/** Who checked the joint engagement, when and with what result; all three are needed. */
function RecordCheck({ id }: { id: string }) {
  const { form, bind } = useFields({ checked_by: "", checked_on: today(), note: "" });
  const save = useEngagementChange(id);
  return (
    <form className="dk-inline" onSubmit={(e) => { e.preventDefault(); save.mutate(() => actions.jointCheck(id, form)); }}>
      <label className="field-label">Checked by<input required {...bind("checked_by")} /></label>
      <label className="field-label">Checked on<input type="date" required max={today()} {...bind("checked_on")} /></label>
      <label className="field-label dk-grow">Note<input required {...bind("note")} /></label>
      <button type="submit" className="wg-button" disabled={save.isPending} aria-busy={save.isPending}>Record the check</button>
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
    </form>
  );
}

/** The joint engagement on the page: waiting until compliance has checked it, then with the name of the checker. */
export function Joint({ page, joint, mayChange, onChange }: { page: OnePage; joint: NonNullable<OnePage["joint"]>; mayChange: boolean; onChange: () => void }) {
  return (
    <section>
      <h2>Joint engagement</h2>
      {joint.check
        ? <p>Checked by {joint.check.checked_by} on {dayMonth(joint.check.checked_on)}. <span className="muted">{joint.check.note}</span></p>
        : <p><b className="dk-amber">Waiting for compliance</b> <span className="muted">Nothing is shared before that.</span></p>}
      {!joint.check && mayChange && <RecordCheck id={page.engagement_id} />}
      <WhoTakesPart joint={joint} />
      {mayChange && <button type="button" className="wg-button" onClick={onChange}>Change investors</button>}
    </section>
  );
}
