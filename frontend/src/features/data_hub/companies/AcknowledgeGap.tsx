import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { acknowledgeGap } from "./api";
import { voteWord, type NextMeeting, type Vote } from "./company360";
import { useStewardshipChanged } from "./companyQueries";
import { dateText } from "./companyStewardship";
import { Details } from "./Details";
import "./companyPanel.css";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";
import { GAP } from "../../../lib/gap";

type Props = { companyRef: string; companyId: string; vote: Vote; topics: { id: string; theme: string }[]; next: NextMeeting | null; onClose: () => void };

/** The form behind `Acknowledge gap` (spec company-360, slice 3): a vote with management that a topic said otherwise about, explained by a reason. */
export function AcknowledgeGap({ companyRef, companyId, vote, topics, next, onClose }: Props) {
  const [topic, setTopic] = useState(topics[0]?.id ?? "");
  const [item, setItem] = useState("");
  const [reason, setReason] = useState("");
  const changed = useStewardshipChanged(companyId);
  const save = useMutation({
    mutationFn: () => acknowledgeGap(companyRef, { item_id: vote.item_id, engagement_id: topic, reason, next_item_id: item || null }),
    onSuccess: async () => { await changed(); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  const year = next?.date.slice(0, 4);
  return (
    <form className="co-form" onSubmit={submit}>
      <Details rows={[["Vote", `${vote.item_number ? `Item ${vote.item_number}${GAP}` : ""}${vote.description ?? "No description"}`], ["Meeting", dateText(vote.date)], ["Our vote", voteWord(vote.vote)], ["Gap", vote.gap_reason]]} />
      {topics.length > 1 && (
        <label className="field-label">Topic<select value={topic} onChange={(e) => setTopic(e.target.value)}>{topics.map((t) => <option key={t.id} value={t.id}>{t.theme}</option>)}</select></label>
      )}
      {next && next.items.length > 0 && (
        <label className="field-label">Link to {year} AGM
          <select value={item} onChange={(e) => setItem(e.target.value)}>
            <option value="">No item</option>
            {next.items.map((i) => <option key={i.item_id} value={i.item_id}>{`Item ${i.item_number ?? "—"}, ${i.description ?? "No description"}`}</option>)}
          </select>
        </label>
      )}
      <label className="field-label">Reason<textarea required rows={4} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      {save.isError && <p className="error-text" role="alert">{apiMessage(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </form>
  );
}
