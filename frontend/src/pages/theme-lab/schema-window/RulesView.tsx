import { useState } from "react";
import { StepTabs } from "../../../components/StepTabs";
import { isNoteOnly, ruleIdOf, schemaRules, type SchemaRule } from "../../../lib/fieldRules";
import { randomId } from "../../../lib/randomId";
import type { DataPointSchema, FieldDefinition } from "../../../types";
import { AppliesChoice, RuleInputs } from "../../../features/transition/workbench/RuleInputs";
import { Suggestions, useSuggestions } from "../../../features/transition/workbench/RuleSuggestions";
import { checkForm, KIND_NAMES, newRuleForm, NOT_DURING, onlyAfter, previewOf, withRule, withSuggestion, withoutRule, type RuleForm, type RuleKind } from "../../../features/transition/workbench/ruleForm";
import { NOTE_ONLY } from "../../../features/transition/workbench/testTexts";
import type { Draft } from "./draftApi";

const KINDS = (Object.entries(KIND_NAMES) as [RuleKind, string][]).filter(([id]) => id !== "formula").map(([id, label]) => ({ id, label }));
const ALL = "all";

function ifBroken(rule: SchemaRule, fields: FieldDefinition[]): string {
  const noteOnly = isNoteOnly(rule, fields);
  if (!rule.during) return noteOnly ? NOTE_ONLY : "The value is kept, marked and sent to Review.";
  return `ARP reads the report once more. If the rule is still broken, the value is kept${noteOnly ? " with a note." : ", marked and sent to Review."}`;
}

/** The word of a value without its activity: "Revenue amount" for "Electrolysers: revenue amount". */
const bare = (name: string) => name.replace(/^.*?: /, "").replace(/^./, (c) => c.toUpperCase());

/** `form` for another activity: every field it names, with the id of that activity. Null when that activity lacks one of them. */
function translated(form: RuleForm, from: string, to: string, have: Set<string>): RuleForm | null {
  const move = (id: string) => (id ? to + id.slice(from.length) : id);
  const next = { ...form, field: move(form.field), other: move(form.other), parts: form.parts.map(move) };
  return [next.field, ...(form.kind === "needs" || form.kind === "compare" ? [next.other] : []), ...next.parts].every((id) => !id || have.has(id)) ? next : null;
}

/** The rules of the schema and a form for a new one, for all activities or for one. The two built-in checks stand at the end. */
export function RulesView({ view, themeId, disabled, save }: { view: Draft; themeId: string; disabled: boolean; save: (fields: FieldDefinition[]) => Promise<boolean> }) {
  const fields = (view.schema.fields ?? []) as unknown as FieldDefinition[];
  const rules = schemaRules(fields);
  const activities = view.groups[0]?.activities ?? [];
  const prefix = (id: string) => `${themeId}_${id}_`;
  const activityOf = (fieldId: string) => activities.filter((a) => fieldId.startsWith(prefix(a.activity_id))).sort((a, b) => b.activity_id.length - a.activity_id.length)[0];
  const [adding, setAdding] = useState(false);
  const [applies, setApplies] = useState(ALL);
  const [form, setForm] = useState<RuleForm>(newRuleForm("compare"));
  const [said, setSaid] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const suggested = useSuggestions(view.schema as unknown as DataPointSchema);

  const have = new Set(fields.map((f) => f.field_id));
  const own = (id: string) => fields.filter((f) => f.field_id.startsWith(prefix(id)));
  const reference = applies === ALL ? activities.map((a) => a.activity_id).sort((x, y) => own(y).length - own(x).length)[0] : applies;
  // A value reads as the window names it ("On the market", not "commercial-stage evidence"), so a rule says what the person switched.
  const label = new Map(view.groups.flatMap((g) => g.activities.flatMap((a) => a.values)).map((v) => [String(v.field_id), String(v.name)]));
  const pool = reference ? own(reference).map((f) => ({ ...f, name: label.get(f.field_id) ?? (applies === ALL ? bare(f.name) : f.name) })) : [];
  const checked = checkForm(form, pool, null);
  const preview = previewOf(form, pool, null);

  const add = async () => {
    setBusy(true);
    let next = fields;
    let done = 0;
    const targets = applies === ALL ? activities.map((a) => a.activity_id) : [applies];
    for (const id of targets) {
      const mine = id === reference ? form : translated(form, prefix(reference), prefix(id), have);
      if (mine) { next = withRule(next, mine, null, randomId()).fields; done += 1; }
    }
    const lack = targets.length - done;
    const ok = await save(next);
    setBusy(false);
    if (ok) {
      setSaid(applies === ALL ? `Added to ${done} of ${targets.length} activities.${lack ? ` ${lack === 1 ? "One lacks" : `${lack} lack`} a value.` : ""}` : "Rule added.");
      setAdding(false);
      setForm(newRuleForm("compare"));
    }
  };
  const remove = async (rule: SchemaRule) => { setBusy(true); const ok = await save(withoutRule(fields, rule)); setBusy(false); if (ok) setSaid("Rule deleted."); };
  const suggest = async (s: Parameters<typeof withSuggestion>[1]) => { const ok = await save(withSuggestion(fields, s).fields); if (ok) { suggested.take(s); setSaid("Rule added."); } };

  return (
    <div className="sw-rules">
      {!disabled && (
        <div className="sw-rules-bar">
          <button type="button" disabled={busy} onClick={() => { setAdding(!adding); setSaid(null); }}>{adding ? "Cancel rule" : "New rule"}</button>
          <button type="button" className="secondary" disabled={busy || suggested.running} aria-busy={suggested.running} onClick={suggested.ask}>Suggest rules</button>
        </div>
      )}
      {said && <p className="sw-said" role="status">{said}</p>}
      {adding && (
        <form className="sw-rule-form" aria-label="New rule" noValidate onSubmit={(e) => { e.preventDefault(); if (checked.ok) void add(); }}>
          <label><span className="swb-label">Applies to</span>
            <select aria-label="Applies to" value={applies} onChange={(e) => { setApplies(e.target.value); setForm(newRuleForm(form.kind)); }}>
              <option value={ALL}>All activities</option>
              {activities.map((a) => <option key={a.activity_id} value={a.activity_id}>{a.name}</option>)}
            </select></label>
          <StepTabs label="Kind of rule" tabs={KINDS.map((t) => ({ ...t, disabled: busy }))} active={form.kind} onSelect={(kind) => setForm({ ...newRuleForm(kind as RuleKind), during: form.during })} />
          <RuleInputs form={form} fields={pool} onForm={setForm} />
          <AppliesChoice during={form.during} notDuring={onlyAfter(form, pool, null) ? NOT_DURING.made : null} onChange={(during) => setForm({ ...form, during })} />
          {checked.problem ? <p className="error-text" role="alert">{checked.problem}</p> : <div className="swb-reads"><span className="swb-label">The rule reads</span><p>{preview?.sentence ?? "—"}</p></div>}
          <div className="sw-own-actions"><button type="submit" disabled={busy || !checked.ok} aria-busy={busy}>Add rule</button></div>
        </form>
      )}
      <Suggestions fields={fields} found={suggested} busy={busy} onAdd={(s) => void suggest(s)} />
      <div className="tb-table-wrap">
        <table className="tb-table sw-table" aria-label="Rules">
          <thead><tr><th scope="col">Rule</th><th scope="col">Applies to</th><th scope="col">Checked</th><th scope="col">If it is broken</th>{!disabled && <th scope="col"><span className="visually-hidden">Delete</span></th>}</tr></thead>
          <tbody>
            {rules.map((r) => (
              <tr key={ruleIdOf(r)}>
                <td data-label="Rule">{r.sentence}</td>
                <td data-label="Applies to">{activityOf(r.field_id)?.name ?? "Other values"}</td>
                <td data-label="Checked">{r.during ? "While reading" : "After reading"}</td>
                <td className="sw-told" data-label="If it is broken">{ifBroken(r, fields)}</td>
                {!disabled && <td><button type="button" className="secondary" disabled={busy} onClick={() => void remove(r)}>Delete</button></td>}
              </tr>
            ))}
            <tr className="sw-builtin"><td data-label="Rule">Every answer has a quote</td><td data-label="Applies to">All activities</td><td data-label="Checked">After reading</td><td className="sw-told" data-label="If it is broken">The value is kept, marked and sent to Review.</td>{!disabled && <td />}</tr>
            <tr className="sw-builtin"><td data-label="Rule">Percentages lie between 0 and 100</td><td data-label="Applies to">All activities</td><td data-label="Checked">After reading</td><td className="sw-told" data-label="If it is broken">The value is kept, marked and sent to Review.</td>{!disabled && <td />}</tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}
