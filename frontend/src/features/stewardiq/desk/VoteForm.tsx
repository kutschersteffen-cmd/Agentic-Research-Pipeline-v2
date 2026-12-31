import { useState } from "react";
import { dayMonth } from "../../../lib/issuer360";
import { Choice } from "./Choice";
import { DeskForm, Field } from "./DeskForm";
import { voteActions, useVoteChange } from "./engagementApi";
import { engagementPath, type OnePage } from "./engagements";
import { changeable, type Line } from "./voteWords";

type Answer = "against" | "reason" | "other_topic";
const DECIDE: Partial<Record<Answer, string>> = { against: "Against the board, because the goal is open", reason: "With the board all the same" };
const EXPLAIN: Partial<Record<Answer, string>> = { reason: "On purpose", other_topic: "Not about this goal" };

/** `Decide` before a meeting, `Add reason` after it: what we do about a vote with the board while the goal is open. */
export function VoteForm({ page, line, onDone }: { page: OnePage; line: Line; onDone: () => void }) {
  const items = line.ahead ? changeable(line) : [];
  const [answer, setAnswer] = useState<Answer>(items.length ? "against" : "reason");
  const [picked, setPicked] = useState(items.length === 1 ? [items[0].item_id] : []);
  const [typed, setReason] = useState<string | null>(null);
  const save = useVoteChange(page.engagement_id);
  const against = answer === "against";
  const reason = typed ?? (against ? `The goal is still open: ${page.goal}` : "");
  const send = () => save.mutate(
    () => (against ? voteActions.against(page.engagement_id, line.meeting_id, { item_ids: picked, reason }) : voteActions.note(page.engagement_id, line.meeting_id, { answer, text: answer === "reason" ? reason : null })),
    { onSuccess: onDone });
  const toggle = (id: string) => setPicked(picked.includes(id) ? picked.filter((p) => p !== id) : [...picked, id]);
  return (
    <DeskForm list={engagementPath(page.engagement_id)} title={line.ahead ? "How we vote while the goal is open" : "Why we voted with the board"} save="Save" pending={save.isPending || (against && picked.length === 0)} sending={save.isPending} error={save.error} onCancel={onDone} onSave={send}>
      <div className="dk-row"><span>Goal</span><p>{page.goal}</p></div>
      <div className="dk-row"><span>Meeting</span><p>{dayMonth(line.day)}</p></div>
      <Choice<Answer> label="Our vote" options={!line.ahead ? EXPLAIN : items.length ? DECIDE : { reason: DECIDE.reason }} value={answer} onChange={setAnswer} />
      {against && (
        <div className="dk-row" role="group" aria-label="Items"><span>Items</span>
          <div className="dk-choice dk-vote-items">{items.map((i) => <div key={i.item_id}><label><input type="checkbox" checked={picked.includes(i.item_id)} onChange={() => toggle(i.item_id)} />{i.text}</label></div>)}{picked.length === 0 && <small>Choose at least one.</small>}</div>
        </div>
      )}
      {answer !== "other_topic" && (
        <Field label="Reason" note={against ? "Goes to the Proxy Desk as a request, which is approved there. ARP does not vote itself." : "Stands on the engagement."}>
          <textarea rows={3} required minLength={against ? 20 : undefined} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      )}
    </DeskForm>
  );
}
