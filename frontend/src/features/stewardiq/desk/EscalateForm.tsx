import { useState } from "react";
import { Choice } from "./Choice";
import { DeskForm, Field } from "./DeskForm";
import { actions, useEngagementChange } from "./engagementApi";
import { AGREES, engagementPath, nextEscalations, stageText, type EscalationStep, type OnePage } from "./engagements";
import { useFields } from "./useFields";
import { DayField } from "../../../components/DayField";

const NOTES: Partial<Record<EscalationStep, string>> = { vote_against_management: "ARP recommends a vote, it never casts one" };

/** `Escalate`: the stages above the current one, from light to strong. */
export function EscalateForm({ page, onDone }: { page: OnePage; onDone: () => void }) {
  const [step, setStep] = useState<EscalationStep | null>(null);
  const { form, bind, fill } = useFields({ reason: "", agreed_with: "", next_step: "", next_step_due: "" });
  const save = useEngagementChange();
  const steps = nextEscalations(page.escalation_stage);
  return (
    <DeskForm list={engagementPath(page.engagement_id)} title="Escalate" save={steps.length ? "Save" : undefined} pending={save.isPending} error={save.error} onCancel={onDone}
      onSave={() => step && save.mutate(() => actions.escalate(page.engagement_id, { ...form, step, next_step_due: form.next_step_due || null }), { onSuccess: onDone })}>
      {steps.length === 0 ? <p>The strongest stage is reached already.</p> : (
        <>
          <Choice label="Next stage" options={Object.fromEntries(steps.map((s) => [s, stageText(s)])) as Partial<Record<EscalationStep, string>>} notes={NOTES} value={step} onChange={setStep} />
          <Field label="Why now"><textarea rows={2} required {...bind("reason")} /></Field>
          {step && AGREES[step] && <Field label="Agreed with" note={`${AGREES[step]} should agree.`}><input {...bind("agreed_with")} /></Field>}
          <Field label="Next step"><input required={!!form.next_step_due} placeholder="Optional" {...bind("next_step")} /></Field>
          <Field label="Due"><DayField value={form.next_step_due} onChange={(next_step_due) => fill({ next_step_due })} /></Field>
        </>
      )}
    </DeskForm>
  );
}
