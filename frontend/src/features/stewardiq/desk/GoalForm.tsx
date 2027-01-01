import { actions, useEngagementChange } from "./engagementApi";
import { engagementPath, type OnePage } from "./engagements";
import { DeskForm, Field } from "./DeskForm";
import { useFields } from "./useFields";
import { DayField } from "../../../components/DayField";

/** `Edit goal`, and `Turn into an engagement` on an information talk, which has no goal to change yet. */
export function GoalForm({ page, onDone }: { page: OnePage; onDone: () => void }) {
  const before = { goal: page.goal ?? "", until: page.objective?.target_date ?? "" };
  const { form, bind, fill } = useFields({ ...before, measured_by: page.objective?.measured_by ?? "", lead: page.lead ?? "", reason: "" });
  const save = useEngagementChange();
  const changes = !!page.objective && (form.goal.trim() !== before.goal || form.until !== before.until);
  return (
    <DeskForm list={engagementPath(page.engagement_id)} title={page.purpose === "information" ? "Turn into an engagement" : "Edit goal"} save="Save" pending={save.isPending} error={save.error} onCancel={onDone}
      onSave={() => save.mutate(() => actions.goal(page.engagement_id, form), { onSuccess: onDone })}>
      <Field label="What should change"><textarea rows={2} required {...bind("goal")} /></Field>
      <Field label="Measured by"><textarea rows={2} {...bind("measured_by")} /></Field>
      <Field label="Until"><DayField required value={form.until} onChange={(until) => fill({ until })} /></Field>
      <Field label="Lead"><input required {...bind("lead")} /></Field>
      {page.objective && <Field label="Why the change"><textarea rows={2} required={changes} placeholder="Needed when you change the goal or the date" {...bind("reason")} /></Field>}
    </DeskForm>
  );
}
