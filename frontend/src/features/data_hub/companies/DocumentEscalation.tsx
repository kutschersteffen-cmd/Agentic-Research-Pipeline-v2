import { Icon } from "../../../components/Icon";
import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useListSearch } from "../../../lib/useListSearch";
import { ESCALATIONS, stageText } from "../../stewardiq/desk/engagements";
import { escalateEngagement } from "./api";
import { EXPECTED_WORDS, type ExpectedItem, type NextMeeting } from "./company360";
import { useStewardshipChanged } from "./companyQueries";
import { dateText, meetingTypeName } from "./companyStewardship";
import type { Engagement } from "./stewardshipPage";
import { apiMessage } from "../../../lib/apiError";
import "./companyPanel.css";
import { GAP } from "../../../lib/gap";

type Step = keyof typeof ESCALATIONS;
const STEPS = Object.keys(ESCALATIONS) as Step[];
const VOTE_STAGE = STEPS.indexOf("vote_against_management");
/** Proponents that are not the company's own: no vote against these items is recorded here. */
const NOT_THE_COMPANY = ["shareholder", "security holder"];

/** The stage the form starts on: stage 4, or the next one above the current when that is higher. */
const firstStage = (current: Step): number => Math.max(VOTE_STAGE, STEPS.indexOf(current) + 1);

const forecast = (item: ExpectedItem): string => `Item ${item.item_number ?? "—"}${GAP}${item.expected ? EXPECTED_WORDS[item.expected] : "Not evaluated yet"} → Against`;

type Props = { companyId: string; engagement: Engagement; meeting: NextMeeting | null; onClose: () => void };

/** The form behind `Document escalation` (spec company-360, slice 3): one more stage of the ladder, with the items of the next meeting we warn about. */
export function DocumentEscalation({ companyId, engagement, meeting, onClose }: Props) {
  const current = STEPS.indexOf(engagement.escalation_stage);
  const [step, setStep] = useState(firstStage(engagement.escalation_stage));
  const [owner, setOwner] = useState(engagement.lead ?? "");
  const [meetingId, setMeetingId] = useState(meeting?.meeting_id ?? "");
  const [ticked, setTicked] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const changed = useStewardshipChanged(companyId);
  const withItems = step >= VOTE_STAGE && !!meeting && meetingId === meeting.meeting_id;
  const candidates = (meeting?.items ?? []).filter((i) => !NOT_THE_COMPANY.includes((i.proponent ?? "").trim().toLowerCase()));
  const { shown, search } = useListSearch(candidates, (i) => `${i.item_number ?? ""} ${i.description ?? ""}`, "Search items");
  const chosen = withItems ? candidates.filter((i) => ticked.includes(i.item_id)) : [];
  const changing = chosen.filter((i) => i.expected !== "against" && i.expected !== "withhold"); // an item already expected against stays as it is
  const save = useMutation({
    mutationFn: () => escalateEngagement(engagement.engagement_id, {
      step: STEPS[step], reason, owner, meeting_id: meetingId || null, against_item_ids: chosen.map((i) => i.item_id),
    }),
    onSuccess: async () => { await changed(); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  const tick = (id: string, on: boolean) => setTicked(on ? [...ticked, id] : ticked.filter((t) => t !== id));
  return (
    <form className="co-form" onSubmit={submit}>
      <fieldset className="co-stack">
        <legend>Escalation ladder stage</legend>
        {STEPS.map((s, i) => (
          <label key={s}><input type="radio" name="stage" disabled={i <= current} checked={step === i} onChange={() => setStep(i)} />{stageText(s)}</label>
        ))}
      </fieldset>
      <label className="field-label">Steward owner<input required pattern=".*\S.*" value={owner} onChange={(e) => setOwner(e.target.value)} /></label>
      <label className="field-label">Linked shareholder meeting
        <select value={meetingId} onChange={(e) => setMeetingId(e.target.value)}>
          {meeting && <option value={meeting.meeting_id}>{`${meetingTypeName(meeting.meeting_type)}, ${dateText(meeting.date)}`}</option>}
          <option value="">None</option>
        </select>
      </label>
      {step >= VOTE_STAGE && meeting && meetingId && (
        engagement.objectives.length === 0 ? <p>Set an objective first.</p> : (
          <fieldset className="co-stack">
            <legend>Vote against these items</legend>
            {search}
            <div className="scroll-box co-items">
              {shown.map((i) => (
                <label key={i.item_id}><input type="checkbox" checked={ticked.includes(i.item_id)} onChange={(e) => tick(i.item_id, e.target.checked)} />{`Item ${i.item_number ?? "—"}${GAP}${i.description ?? "No description"}`}</label>
              ))}
            </div>
          </fieldset>
        )
      )}
      <label className="field-label">Documented rationale &amp; evidence<textarea required rows={4} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      {step === VOTE_STAGE && <p className="muted">ARP recommends a vote, it never casts one.</p>}
      <div>
        <h3>Changes in the forecast</h3>
        {changing.length === 0 ? <p className="muted">No change.</p> : <ul className="c3-plain">{changing.map((i) => <li key={i.item_id}>{forecast(i)}</li>)}</ul>}
      </div>
      {save.isError && <p className="error-text" role="alert">{apiMessage(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Escalation" />Record escalation</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </form>
  );
}
