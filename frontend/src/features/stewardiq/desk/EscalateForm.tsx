import { useState } from "react";
import { Choice } from "./Choice";
import { DeskForm, Field } from "./DeskForm";
import { actions, useEngagementChange } from "./engagementApi";
import { AGREES, ESCALATIONS, nextEscalations, type EscalationStep, type OnePage } from "./engagements";
import { useFields } from "./useFields";

const NOTES: Partial<Record<EscalationStep, string>> = {
  join_investors: "Needs a check by compliance", recommend_vote_against: "ARP recommends a vote, it never casts one", propose_reduce: "The portfolio manager decides",
};

/** `Escalate`: the steps above the last one, from light to strong. `Join other investors` goes on to who takes part. */
export function EscalateForm({ page, onJoint, onDone }: { page: OnePage; onJoint: () => void; onDone: () => void }) {
  const [step, setStep] = useState<EscalationStep | null>(null);
  const { form, bind } = useFields({ reason: "", agreed_with: "", next_step: "", next_step_due: "" });
  const save = useEngagementChange(page.engagement_id);
  const steps = nextEscalations(page.escalation);
  const pick = (id: EscalationStep) => (id === "join_investors" ? onJoint() : setStep(id));
  return (
    <DeskForm title="Escalate" save={steps.length ? "Save" : undefined} pending={save.isPending} error={save.error} onCancel={onDone}
      onSave={() => step && save.mutate(() => actions.escalate(page.engagement_id, { ...form, step, next_step_due: form.next_step_due || null }), { onSuccess: onDone })}>
      {steps.length === 0 ? <p>The strongest step is taken already.</p> : (
        <>
          <Choice label="Next stronger step" options={Object.fromEntries(steps.map((s) => [s, ESCALATIONS[s]])) as Partial<Record<EscalationStep, string>>} notes={NOTES} value={step} onChange={pick} />
          <Field label="Why now"><textarea rows={2} required {...bind("reason")} /></Field>
          {step && AGREES[step] && <Field label="Agreed with" note={`${AGREES[step]} should agree.`}><input {...bind("agreed_with")} /></Field>}
          <Field label="Next step"><input required={!!form.next_step_due} placeholder="Optional" {...bind("next_step")} /></Field>
          <Field label="Due"><input type="date" {...bind("next_step_due")} /></Field>
        </>
      )}
    </DeskForm>
  );
}
