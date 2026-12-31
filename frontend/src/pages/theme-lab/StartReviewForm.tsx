import { useState } from "react";
import { Failure, Field } from "../theme-builder/parts";
import { refOf, useThemeAction, type ThemeState } from "../theme-builder/themeApi";
import { startReview, type LeaveRule } from "./reviewApi";
import { LEAVE_RULES, day, nextQuarter } from "./reviewWords";

/** The form that starts a review: the name is the quarter after the last approval. */
export function StartReviewForm({ theme }: { theme: ThemeState }) {
  const { last_approved: base } = theme;
  const [name, setName] = useState(base ? nextQuarter(base.approved_at) : "");
  const [cutOff, setCutOff] = useState("");
  const [due, setDue] = useState("");
  const [rule, setRule] = useState<LeaveRule>("second");
  const start = useThemeAction(() => startReview(refOf(theme), { name: name.trim(), cut_off: cutOff || null, due: due || null, leave_rule: rule }));
  return (
    <form className="tl-form" onSubmit={(e) => { e.preventDefault(); start.mutate(undefined); }}>
      <h2>Start a review</h2>
      <div className="tb-fields">
        <Field label="Name"><input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Reports published until"><input type="date" value={cutOff} onChange={(e) => setCutOff(e.target.value)} /></Field>
        <Field label="Delivery"><input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
      </div>
      <fieldset className="tl-rules">
        <legend>A member leaves</legend>
        {LEAVE_RULES.map(([id, label]) => <label key={id}><input type="radio" name="leave-rule" checked={rule === id} onChange={() => setRule(id)} />{label}</label>)}
      </fieldset>
      <Failure of={start.error} />
      <div className="tb-actions">
        <button type="submit" disabled={!name.trim() || start.isPending} aria-busy={start.isPending}>Start review</button>
      </div>
      {base && <p className="muted">It compares with the list approved on {day(base.approved_at)} ({base.count} {base.count === 1 ? "company" : "companies"}).</p>}
    </form>
  );
}
