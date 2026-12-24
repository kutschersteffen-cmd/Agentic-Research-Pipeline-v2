import { CAUSE, CAUSES, checks, DIRECTION, DIRECTIONS, FACT, factName, ruleId, ruleName, type Cause, type Direction, type RatingIn } from "../reviews";
import type { MeetingFact, MeetingItem } from "../votes";

/** The rating being written. `direction` is empty until the person picks one; `subject` is the fact id, fact key or rule id its cause asks for. A rating given before the
 * recommendation is shown has no cause until the server says that it differs. */
export type Draft = { direction: Direction | ""; cause: Cause | null; subject: string; reason: string };
export const newDraft = (blind: boolean): Draft => ({ direction: "", cause: blind ? null : "judgement", subject: "", reason: "" });
type Subject = [id: string, name: string];

export const DIFFERS = "Say what was wrong"; // the server's answer to a rating without a cause that is not the recommendation
const NO_VOTE = "Saved in ARP only. No vote is sent.";

/** What a cause can point to on this item; empty for a cause that names nothing. */
export function subjects(cause: Cause | null, item: MeetingItem, facts: MeetingFact[], missing: string[]): Subject[] {
  if (cause === "fact_wrong") return facts.map((f) => [f.fact_id, factName(f.fact_key)]);
  if (cause === "rule_misfit") return (item.recommendation ? checks(item.recommendation) : []).map((t) => [ruleId(t), ruleName(ruleId(t))]);
  if (cause !== "fact_missing") return [];
  const known = new Set(facts.map((f) => f.fact_key));
  return [...missing, ...Object.keys(FACT).filter((k) => !known.has(k) && !missing.includes(k))].map((k) => [k, factName(k)]);
}

export function ratingOf(draft: Draft, item: MeetingItem, facts: MeetingFact[]): RatingIn {
  const { cause, subject, reason } = draft;
  const direction = draft.direction as Direction; // the form cannot be sent without one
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

export function sentence(error: string): string {
  if (error === DIFFERS) return "The house policy recommends something else. Say what was wrong, or change your rating.";
  return error.startsWith("Write a reason") ? `${error}. It is what improves the approach.` : error;
}

export function CorrectionForm({ draft, options, busy, onDraft, onSave }: {
  draft: Draft; options: Subject[]; busy: boolean; onDraft: (d: Draft | null) => void; onSave: (d: Draft) => void;
}) {
  const subject = options.some(([id]) => id === draft.subject) ? draft.subject : (options[0]?.[0] ?? "");
  const set = (change: Partial<Draft>) => onDraft({ ...draft, subject, ...change });
  return (
    <form className="pd-form" onSubmit={(e) => { e.preventDefault(); onSave({ ...draft, subject }); }}>
      <label>{draft.cause ? "Correct recommendation" : "Your recommendation"}
        <select required value={draft.direction} onChange={(e) => set({ direction: e.target.value as Direction })}>
          {!draft.direction && <option value="">Choose…</option>}
          {DIRECTIONS.map((d) => <option key={d} value={d}>{DIRECTION[d]}</option>)}
        </select>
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
