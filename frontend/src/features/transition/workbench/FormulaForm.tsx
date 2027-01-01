import { useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { apiMessage } from "../../../lib/apiError";
import { formulaOf, type SchemaRule } from "../../../lib/fieldRules";
import { randomId } from "../../../lib/randomId";
import { useStableCallback } from "../../../lib/useStableCallback";
import type { DataPointSchema, FieldDefinition, FormulaRule } from "../../../types";
import { FormulaExamples } from "./FormulaExamples";
import { FormulaText } from "./FormulaText";
import { listName, withField, withReady, type FormulaInput, type Problem } from "./formulaForm";
import { draftFormula } from "./queries";
import { READY_RULES } from "./readyRules";
import { FieldPicker } from "./RuleInputs";
import { RuleFrame, type FrameProps } from "./RuleFrame";
import { brokenText, isMade, typedId, type RuleForm } from "./ruleForm";
import { useFormula } from "./useFormula";

const FUNCTIONS: [call: string, meaning: string][] = [
  ["about(a, b, 2 %)", "a equals b, give or take 2 % (or a number)"],
  ["year_before([Field])", "the value one year earlier"],
  ["sum_found(a, b)", "adds the parts that were found, skips the others"],
  ["total([Field])", "adds all rows of a field, for example all segments"],
  ["falls([Field], 5)", "the last of 5 years is lower than the first"],
  ["rises([Field], 5)", "the last of 5 years is higher than the first"],
  ["found([Field])", "the report gives this value"],
  ["abs(a - b)", "the size of a difference, without the sign"],
  ["if(condition, a, b)", "a when the condition is true, else b"],
  ["at_least(2, a, b, c)", "at least 2 of the conditions are true"],
  ["min(a, b)", "the smallest number"],
  ["max(a, b)", "the largest number"],
  ['contains([Field], "word")', "the text holds the word, or one of several words"],
  ["year([Date field])", 'the year of a date; write a date as "2030-12-31"'],
  ['answer("question")', "the report says yes to a question"],
];

/** The tab `Formula`: a rule as one line of text, for a new rule or for `old`. The server reads it while it is typed. */
export function FormulaForm({ schema, old, form, onForm, onRule, ...frame }: {
  schema: DataPointSchema; old: SchemaRule | null; form: RuleForm; onForm: (form: RuleForm) => void;
  /** Stores the rule at the field that holds it. */
  onRule: (holder: string, rule: FormulaRule) => void;
} & Omit<FrameProps, "ready" | "onSubmit" | "children">) {
  const { fields } = schema;
  const stored = old && { rule: formulaOf(old, fields)!, at: old.field_id };
  const rule = useFormula(schema, form.formula, stored);
  const { input, checked } = rule;
  const [given, setGiven] = useState(""); // the formula ARP put in last; another one was typed by a person
  const [waiting, setWaiting] = useState<FormulaInput | null>(null); // what would replace a typed formula

  const change = (formula: FormulaInput) => onForm({ ...form, formula });
  const fill = (next: FormulaInput) => { change(next); setGiven(next.formula); setWaiting(null); };
  const offer = useStableCallback((next: (input: FormulaInput) => FormulaInput) => {
    if (!input) return;
    if (input.formula.trim() && input.formula !== given) setWaiting(next(input));
    else fill(next(input));
  });
  const [say, setSay] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const draft = useMutation({ mutationFn: () => draftFormula(schema, say) });
  // `onSuccess` stands here and not above: an answer that comes after the form was left must not change the next one.
  const write = () => draft.mutate(undefined, {
    onSuccess: (d) => offer((now) => ({ ...now, formula: d.formula, only_if: d.only_if ?? "", sectors: (d.sectors ?? []).join(", "), holder: "" })),
  });

  if (!input) return ( // it can be left and deleted all the same
    <RuleFrame {...frame} ready={false} onSubmit={() => {}}>
      {rule.error ? <p className="error-text" role="alert">{apiMessage(rule.error)}</p> : <p className="muted loading" role="status">Loading…</p>}
    </RuleFrame>
  );
  const set = (patch: Partial<FormulaInput>) => change({ ...input, ...patch });
  const mistake = checked?.error ?? null;
  const text = (part: Problem["part"]) => ({
    value: input[part], problem: mistake?.part === part ? mistake : null, current: rule.current, fields,
    onChange: (value: string) => set({ [part]: value }), onField: (f: FieldDefinition) => change(withField(input, mistake!, f, fields)),
  });
  const insert = (call: string) => {
    const el = area.current!;
    el.setRangeText(call, el.selectionStart, el.selectionEnd, "end");
    set({ formula: el.value });
    el.focus();
  };
  const madeHolder = rule.offered.some((f) => f.field_id === rule.holder && isMade(f));
  const submit = () => {
    const ready = rule.rule(typedId(old, randomId()));
    if (ready) onRule(rule.holder, ready);
  };
  return (
    <RuleFrame {...frame} ready={rule.complete} onSubmit={submit}>
      <div className="swb-form-flow">
        <label><span className="swb-label">Say it in your own words</span>
          <input value={say} placeholder="Total emissions are Scope 1, 2 and 3 added up" onChange={(e) => setSay(e.target.value)}
            onKeyDown={(e) => { if (e.key !== "Enter") return; e.preventDefault(); if (!draft.isPending) write(); }} /></label>
        <label><span className="swb-label">Or start from a ready-made rule</span>
          <select value="" onChange={(e) => { const ready = READY_RULES[Number(e.target.value)]; offer((now) => withReady(now, ready, fields)); }}>
            <option value="" disabled>Choose a rule</option>
            {READY_RULES.map((r, i) => <option key={r.name} value={i}>{r.name}</option>)}
          </select></label>
      </div>
      <div className="toolbar">
        <button type="button" className="secondary" disabled={draft.isPending} aria-busy={draft.isPending} onClick={write}>Write the formula</button>
        <span className="swb-line" role="status">
          {draft.isPending && <span data-tone="working">ARP writes the formula…</span>}
          {draft.isError && <span className="error-text">{apiMessage(draft.error)}</span>}
        </span>
      </div>
      {waiting && (
        <div className="toolbar" role="alert">
          <span>Replace your formula?</span>
          <button type="button" className="secondary" onClick={() => fill(waiting)}>Replace</button>
          <button type="button" className="secondary" onClick={() => setWaiting(null)}>Keep it</button>
        </div>
      )}
      <FormulaText label="Formula. Type [ to choose a field." area={area} rows={3} {...text("formula")} />
      <details>
        <summary>What a formula can do</summary>
        <ul className="swb-functions">
          {FUNCTIONS.map(([call, meaning]) => (
            <li key={call}><button type="button" className="link-button" onClick={() => insert(call)}>{call}</button> <span className="muted">{meaning}</span></li>
          ))}
          <li className="muted">{"Also: + - * / ^ ( ), <= < >= > = !=, and, or, not, yes, no."}</li>
        </ul>
      </details>
      <div className="swb-reads">
        <span className="swb-label">The rule reads</span>
        <p>{checked?.sentence ? `${checked.sentence}.` : <span className="muted">Shown as soon as the formula is complete.</span>}</p>
      </div>
      {rule.readable && <FormulaExamples checked={rule.readable} results={checked?.results ?? []} right={rule.right} examples={input.examples} fields={fields} onChange={(examples) => set({ examples })} />}
      <div className="swb-form-flow">
        <FieldPicker label="Checked at field" value={rule.holder} from={rule.offered.map((f) => ({ id: f.field_id, name: listName(f, fields) }))} onChange={(holder) => set({ holder })} />
        <label><span className="swb-label">Only for sectors</span>
          <input value={input.sectors} placeholder="ISIC codes such as 351, 352. Empty means all." onChange={(e) => set({ sectors: e.target.value })} /></label>
      </div>
      <FormulaText label="Only if" placeholder="Optional, for example [Claims progress] = yes" rows={1} {...text("only_if")} />
      <label><span className="swb-label">If a value is missing</span>
        <select value={input.missing} onChange={(e) => set({ missing: e.target.value as FormulaInput["missing"] })}>
          <option value="not_checked">Say “Not checked” and what is missing</option>
          <option value="review">The same, and send it to Review</option>
        </select></label>
      <label><span className="swb-label">If the rule is broken</span>
        <select value={input.broken} onChange={(e) => set({ broken: e.target.value as FormulaInput["broken"] })}>
          <option value="review">Send the value to Review</option>
          <option value="note">Only show a note at the value</option>
        </select></label>
      <p className="muted">{brokenText(!rule.asks && !madeHolder, input.broken === "note")}</p>
      {(rule.problem || rule.error) && <p className="error-text" role="alert">{rule.problem ?? apiMessage(rule.error)}</p>}
    </RuleFrame>
  );
}
