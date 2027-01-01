import { useState } from "react";
import { engagementPath } from "./engagements";
import { dayMonth } from "../../../lib/issuer360";
import type { S } from "../../../types";
import { Choice } from "./Choice";
import { DeskForm, Field } from "./DeskForm";
import { actions, useEngagementChange } from "./engagementApi";
import { DayField } from "../../../components/DayField";

type Kept = S["CheckIn"]["kept"];
const KEPT: Record<Kept, string> = { yes: "Yes", partly: "Partly", no: "No" };
const NOTES = { partly: "Set a new date for the rest", no: "With no other promise the step goes back to Acknowledged" };

/** `Check`: was the promise kept? A person decides, with the evidence. */
export function CheckForm({ engagementId, promise, onDone }: { engagementId: string; promise: S["Promise"]; onDone: () => void }) {
  const [kept, setKept] = useState<Kept | null>(null);
  const [evidence, setEvidence] = useState("");
  const [rest, setRest] = useState("");
  const [due, setDue] = useState("");
  const save = useEngagementChange();
  const body = { evidence, ...(kept === "partly" && { rest, rest_due: due }) };
  return (
    <DeskForm list={engagementPath(engagementId)} title="Check the promise" save="Save" pending={save.isPending} error={save.error} onCancel={onDone}
      onSave={() => kept && save.mutate(() => actions.check(engagementId, promise.commitment_id, { kept, ...body }), { onSuccess: onDone })}>
      <div className="dk-row"><span>Promise</span><p>{promise.text}{promise.due && <small>Due {dayMonth(promise.due)}</small>}</p></div>
      <Choice label="Is it kept?" options={KEPT} notes={NOTES} value={kept} onChange={setKept} />
      <Field label="Evidence"><textarea rows={2} required placeholder="Where it can be seen, with the page" value={evidence} onChange={(e) => setEvidence(e.target.value)} /></Field>
      {kept === "partly" && <Field label="What is missing"><textarea rows={2} required value={rest} onChange={(e) => setRest(e.target.value)} /></Field>}
      {kept === "partly" && <Field label="New date"><DayField required value={due} onChange={setDue} /></Field>}
    </DeskForm>
  );
}
