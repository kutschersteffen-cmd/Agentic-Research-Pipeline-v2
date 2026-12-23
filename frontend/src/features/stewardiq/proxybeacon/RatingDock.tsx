import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CAUSE, CAUSES, checks, DIRECTION, DIRECTIONS, FACT, factName, reviewKeys, reviewsApi, ruleId, ruleName, type Cause, type Direction, type RatingIn, type VoteRating } from "./reviews";
import { errorDetail, type MeetingFact, type MeetingItem } from "./votes";
import { VoteWord } from "./VoteWord";

/** The rating being written; `subject` is the fact id, fact key or rule id its cause asks for. A rating given before the
 * recommendation is shown has no cause until the server says that it differs. */
export type Draft = { direction: Direction; cause: Cause | null; subject: string; reason: string };
export const newDraft = (blind: boolean): Draft => ({ direction: "for", cause: blind ? null : "judgement", subject: "", reason: "" });
type Subject = [id: string, name: string];

const DIFFERS = "Say what was wrong"; // the server's answer to a rating without a cause that is not the recommendation
const NO_VOTE = "Saved in ARP only. No vote is sent.";

/** What a cause can point to on this item; empty for a cause that names nothing. */
function subjects(cause: Cause | null, item: MeetingItem, facts: MeetingFact[], missing: string[]): Subject[] {
  if (cause === "fact_wrong") return facts.map((f) => [f.fact_id, factName(f.fact_key)]);
  if (cause === "rule_misfit") return (item.recommendation ? checks(item.recommendation) : []).map((t) => [ruleId(t), ruleName(ruleId(t))]);
  if (cause !== "fact_missing") return [];
  const known = new Set(facts.map((f) => f.fact_key));
  return [...missing, ...Object.keys(FACT).filter((k) => !known.has(k) && !missing.includes(k))].map((k) => [k, factName(k)]);
}

function ratingOf(draft: Draft, item: MeetingItem, facts: MeetingFact[]): RatingIn {
  const { direction, cause, subject, reason } = draft;
  if (!cause) return { direction };
  const wrong = cause === "fact_wrong" ? facts.find((f) => f.fact_id === subject) : undefined;
  return {
    direction, cause, reason,
    fact_id: wrong?.fact_id ?? null,
    fact_key: wrong?.fact_key ?? (cause === "fact_missing" ? subject : null),
    director_name: cause.startsWith("fact") ? item.director_name : null,
    rule_id: cause === "rule_misfit" ? subject : null,
  };
}

/** The own rating of an item: confirm the recommendation, or correct it with a cause and a reason. */
export function RatingDock({ meetingId, item, facts, missing, rating, blind, canWrite, signedIn, draft, onDraft, onNext, onClose }: {
  meetingId: string; item: MeetingItem; facts: MeetingFact[]; missing: string[]; rating: VoteRating | undefined; blind: boolean; canWrite: boolean; signedIn: boolean;
  draft: Draft | null; onDraft: (d: Draft | null) => void; onNext: (() => void) | null; onClose: () => void;
}) {
  const qc = useQueryClient();
  const saved = async () => {
    await qc.invalidateQueries({ queryKey: reviewKeys.reviews(meetingId) });
    onDraft(null);
    void qc.invalidateQueries({ queryKey: reviewKeys.all });
  };
  const rate = useMutation({
    mutationFn: (body: RatingIn) => reviewsApi.rate(item.item_id, body),
    onSuccess: saved,
    onError: (e) => { if (draft && errorDetail(e) === DIFFERS) onDraft({ ...draft, cause: "judgement" }); },
  });
  const withdraw = useMutation({ mutationFn: () => reviewsApi.withdraw(item.item_id), onSuccess: saved });
  const rec = item.recommendation;
  if (!canWrite) return signedIn ? <div className="pd-dock"><p className="pd-note">You can read this research. Rating it needs the analyst role.</p></div> : null;
  if (!rec) return null;
  const direction = rec.policy_direction as Direction;
  const busy = rate.isPending || withdraw.isPending;
  const failed = rate.error ?? withdraw.error;
  const toggle = () => { rate.reset(); onDraft(draft ? null : newDraft(blind)); };
  return (
    <div className="pd-dock">
      <div className="pd-dockrow">
        <h3>Your rating</h3>
        {rating && (
          <>
            <VoteWord direction={rating.direction} />
            <span className="pd-quiet">{rating.confirmed ? `Confirmed by ${rating.by}` : `Corrected by ${rating.by}, ${CAUSE[rating.cause!].toLowerCase()}`}</span>
            <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => withdraw.mutate()}>Change</button>
            <button type="button" className="pd-end" onClick={onNext ?? onClose}>{onNext ? "Next item" : "Finish meeting"}</button>
          </>
        )}
        {!rating && blind && <button type="button" aria-expanded={draft != null} onClick={toggle}>Rate this item</button>}
        {!rating && !blind && (
          <>
            <button type="button" disabled={busy} aria-busy={busy} onClick={() => rate.mutate({ direction })}>Confirm “{DIRECTION[direction]}”</button>
            <button type="button" className="secondary" aria-expanded={draft != null} onClick={toggle}>Correct</button>
            {!draft && <span className="pd-quiet">{NO_VOTE}</span>}
          </>
        )}
      </div>
      {draft && !rating && (
        <CorrectionForm
          draft={draft} options={subjects(draft.cause, item, facts, missing)} busy={busy} onDraft={onDraft}
          onSave={(d) => rate.mutate(ratingOf(d, item, facts))}
        />
      )}
      {failed && <p className="error-text" role="alert">{sentence(errorDetail(failed))}</p>}
    </div>
  );
}

function sentence(error: string): string {
  if (error === DIFFERS) return "The house policy recommends something else. Say what was wrong, or change your rating.";
  return error.startsWith("Write a reason") ? `${error}. It is what improves the approach.` : error;
}

function CorrectionForm({ draft, options, busy, onDraft, onSave }: {
  draft: Draft; options: Subject[]; busy: boolean; onDraft: (d: Draft | null) => void; onSave: (d: Draft) => void;
}) {
  const subject = options.some(([id]) => id === draft.subject) ? draft.subject : (options[0]?.[0] ?? "");
  const set = (change: Partial<Draft>) => onDraft({ ...draft, subject, ...change });
  return (
    <form className="pd-form" onSubmit={(e) => { e.preventDefault(); onSave({ ...draft, subject }); }}>
      <label>{draft.cause ? "Correct recommendation" : "Your recommendation"}
        <select value={draft.direction} onChange={(e) => set({ direction: e.target.value as Direction })}>{DIRECTIONS.map((d) => <option key={d} value={d}>{DIRECTION[d]}</option>)}</select>
      </label>
      {draft.cause && <Why draft={draft} cause={draft.cause} subject={subject} options={options} set={set} />}
      <div className="pd-dockrow pd-wide">
        <button type="submit" disabled={busy} aria-busy={busy}>{draft.cause ? "Save correction" : "Save rating"}</button>
        <button type="button" className="secondary" onClick={() => onDraft(null)}>Cancel</button>
        <span className="pd-quiet">{NO_VOTE}</span>
      </div>
    </form>
  );
}

/** What was wrong, which fact or rule, and the reason. */
function Why({ draft, cause, subject, options, set }: { draft: Draft; cause: Cause; subject: string; options: Subject[]; set: (change: Partial<Draft>) => void }) {
  return (
    <>
      <label>What was wrong
        <select value={cause} onChange={(e) => set({ cause: e.target.value as Cause })}>{CAUSES.map((c) => <option key={c} value={c}>{CAUSE[c]}</option>)}</select>
      </label>
      {options.length > 0 && (
        <label className="pd-wide">{cause === "rule_misfit" ? "Which rule" : "Which fact"}
          <select value={subject} onChange={(e) => set({ subject: e.target.value })}>{options.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
        </label>
      )}
      <label className="pd-wide">Reason
        <textarea rows={3} value={draft.reason} placeholder="What does the source say, and why does it change the recommendation?" onChange={(e) => set({ reason: e.target.value })} />
      </label>
    </>
  );
}
