import { useState } from "react";
import type { S } from "../../../types";
import { Choice } from "./Choice";
import { DeskForm, Field } from "./DeskForm";
import { actions, useEngagementChange } from "./engagementApi";
import { engagementPath, OUR_PARTS, RESULTS, type OnePage } from "./engagements";
import { useFields } from "./useFields";

type Result = S["CloseIn"]["result"];
const { finished, ...OF_A_GOAL } = RESULTS;

/** `Close`: how it ended, what changed, where that can be seen and what we had to do with it. */
export function CloseForm({ page, onDone }: { page: OnePage; onDone: () => void }) {
  const talk = page.purpose === "information";
  const [result, setResult] = useState<Result | null>(talk ? "finished" : null);
  const [part, setPart] = useState<S["CloseIn"]["our_part"]>("not_known");
  const { form, bind } = useFields({ what_changed: "", evidence: "", note: "" });
  const save = useEngagementChange();
  const needsEvidence = result === "reached" || result === "partly";
  return (
    <DeskForm list={engagementPath(page.engagement_id)} title={talk ? "Close the information talk" : "Close the engagement"} save={talk ? "Close talk" : "Close engagement"} pending={save.isPending} error={save.error} onCancel={onDone}
      onSave={() => result && save.mutate(() => actions.close(page.engagement_id, { ...form, result, our_part: part }), { onSuccess: onDone })}>
      <Choice<Result> label="Result" options={talk ? { finished } : OF_A_GOAL} value={result} onChange={setResult} />
      <Field label={talk ? "What we learned" : "What changed"}><textarea rows={2} required {...bind("what_changed")} /></Field>
      <Field label="Evidence"><textarea rows={2} required={needsEvidence} placeholder={needsEvidence ? "A link, or the document with its page" : "Optional"} {...bind("evidence")} /></Field>
      <Choice label="Our part" options={OUR_PARTS} value={part} onChange={setPart} />
      <Field label="Note to the investment team"><textarea rows={2} placeholder="Optional" {...bind("note")} /></Field>
    </DeskForm>
  );
}
