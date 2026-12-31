import { useState } from "react";
import { engagementPath } from "./engagements";
import { DeskForm, Field } from "./DeskForm";
import { actions, useEngagementChange } from "./engagementApi";

/** `Open again`: the closing stays under `What happened`. */
export function ReopenForm({ id, onDone }: { id: string; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const save = useEngagementChange();
  return (
    <DeskForm list={engagementPath(id)} title="Open again" save="Open again" pending={save.isPending} error={save.error} onCancel={onDone}
      onSave={() => save.mutate(() => actions.reopen(id, reason), { onSuccess: onDone })}>
      <Field label="Why"><textarea rows={2} required value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </DeskForm>
  );
}
