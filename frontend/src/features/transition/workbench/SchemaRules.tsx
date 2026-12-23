import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { schemaRules, type SchemaRule } from "../../../lib/fieldRules";
import { randomId } from "../../../lib/randomId";
import { useMe } from "../../../lib/reviewer";
import { openSuggestions, ruleSentence } from "../../../lib/ruleSentence";
import type { DataPointSchema, FieldDefinition, RuleSuggestion, SchemaOverviewRow } from "../../../types";
import { RULEBOOK_SCHEMA_ID } from "../../data_hub/definitions/schemaEdit";
import { AppliesChoice, RuleInputs } from "./RuleInputs";
import { checkForm, formOfRule, newRuleForm, onlyAfter, previewOf, withApplies, withoutRule, withRule, type RuleForm } from "./ruleForm";
import { NextSteps, SchemaHead } from "./SchemaHead";
import { choosable, countOf, schemaPath } from "./tables";
import { useLeaveQuestion } from "./useLeaveQuestion";
import { useSchemaWork } from "./useSchemaWork";
import { useSidePane } from "./useSidePane";

/** What the right side shows: the chosen rule, its form, the form of a new rule, or the question before a rule is deleted. */
type Side = "read" | "edit" | "new" | "delete";

const FIXED = "This rule can be read and deleted here, not changed.";
const appliesText = (during: boolean) => (during ? "During extraction" : "After extraction");
const idOf = (rule: SchemaRule) => `${rule.field_id}/${rule.key}`;

/** `#/transition/workbench/<schema id>/rules`: the rules of a schema, left the list, right the chosen one. Every change is stored at once;
 * the first change of a released schema makes its next version. */
export function SchemaRules({ stored, row }: { stored: DataPointSchema; row: SchemaOverviewRow | undefined }) {
  const me = useMe();
  const navigate = useNavigate();
  const [latest, setLatest] = useState(stored);
  const { note, error, busy, setNote, setError, store } = useSchemaWork(latest);
  const [editing, setEditing] = useState(false); // `Edit` was pressed on a released schema
  const [chosenId, setChosenId] = useState("");
  const [side, setSide] = useState<Side>("read");
  const [form, setForm] = useState<RuleForm>(newRuleForm("compare"));
  // For `Undo`: the fields before a rule was deleted, and what was stored then. It is offered only while nothing newer is stored.
  const [deleted, setDeleted] = useState<{ before: FieldDefinition[]; after: string } | null>(null);
  const { pane, moved } = useSidePane(error);
  // While something is being edited it keeps the content it started from, so the server can refuse to overwrite a newer one.
  if (stored !== latest && side === "read") setLatest(stored);

  const { fields } = latest;
  const rules = schemaRules(fields);
  const chosen = rules.find((r) => idOf(r) === chosenId) ?? rules[0];
  const old = side === "new" ? null : chosen ?? null;
  const ownForm = old && formOfRule(old, fields); // null: a rule without a form, only its `Applies` can change
  const startForm = side === "new" ? newRuleForm(form.kind) : ownForm ?? { ...newRuleForm("compare"), during: !!old?.during };
  const formChanged = side !== "read" && JSON.stringify(form) !== JSON.stringify(startForm);
  const mayEdit = !!me && me.role !== "viewer" && latest.schema_id !== RULEBOOK_SCHEMA_ID;
  const canEdit = mayEdit && (editing || !latest.release_flag);

  const show = (next: Side, content = newRuleForm("compare")) => { setSide(next); setForm(content); setError(null); moved(); if (next !== "read") setNote(null); };
  const { ask, question } = useLeaveQuestion(formChanged, () => show("read"));
  /** Runs `then`, after the question when the open form holds input that is not saved. */
  const leaveForm = (then: () => void) => (formChanged ? ask(then) : then());

  /** Stores `next` and shows the chosen rule; `before` can be brought back with `Undo`. */
  const save = async (next: FieldDefinition[], said: string, before?: FieldDefinition[]) => {
    const saved = await store(next, said);
    if (!saved) return false;
    setDeleted(before ? { before, after: JSON.stringify(saved.fields) } : null);
    show("read");
    return true;
  };
  const checked = checkForm(form, fields, old);
  const preview = previewOf(form, fields, old);
  const submit = async () => {
    const saved = "Saved. The rule applies from the next test.";
    if (old && !ownForm) return void save(withApplies(fields, old, form.during), saved);
    if (checked.ok && (await save(withRule(fields, form, old, randomId()), saved)) && preview) setChosenId(`${preview.field_id}/${preview.key}`);
  };

  const suggested = useSuggestions(latest);
  const add = (s: RuleSuggestion) => {
    const helpers = s.helper_fields.filter((h) => !fields.some((f) => f.field_id === h.field_id));
    const next = [...fields, ...helpers].map((f) => (f.field_id === s.field_id ? { ...f, rules: [...(f.rules ?? []), s.rule] } : f));
    void save(next, "Saved. The rule applies from the next test.").then((ok) => { if (ok) { suggested.take(s); setChosenId(`${s.field_id}/rule:${s.rule.rule_id}`); } });
  };

  const undo = deleted?.after === JSON.stringify(fields) && (
    <button type="button" className="link-button" disabled={busy} onClick={() => void save(deleted.before, "The rule is back.")}>Undo</button>
  );
  const holds = rules.length ? `${countOf(rules.length, "rule")} on ${countOf(fields.length, "field")}` : "no rules yet";
  const bare = !rules.length && side === "read";
  return (
    <div className={bare ? "swb-split swb-split-wide" : "swb-split"}>
      <section className="swb-left" aria-label="Schema">
        <SchemaHead latest={latest} row={row} holds={holds} hint={canEdit && rules.length ? "Click a rule to change it." : ""} message={note && <>{note} {undo}</>}>
          {canEdit && <button type="button" disabled={busy} onClick={() => leaveForm(() => show("new"))}>New rule</button>}
          {canEdit && <button type="button" className="secondary" disabled={busy || suggested.running} onClick={suggested.ask}>Suggest rules</button>}
          {mayEdit && !canEdit && <button type="button" className="secondary" onClick={() => setEditing(true)}>Edit</button>}
          <button type="button" className="secondary" onClick={() => void navigate(schemaPath(latest.schema_id))}>Fields</button>
          {canEdit && <NextSteps latest={latest} quiet />}
        </SchemaHead>
        {error && (side === "read" || side === "delete") && <p className="error-text" role="alert">{error}</p>}
        {rules.length ? (
          <div className="wb-scroll swb-fields swb-rules">
            <table className="plain-table" aria-label="Rules">
              <thead><tr><th scope="col">Rule</th><th scope="col">Applies</th></tr></thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={idOf(r)} {...choosable(side !== "new" && r === chosen, () => { if (r !== chosen || side !== "edit") leaveForm(() => { setChosenId(idOf(r)); show("read"); }); })}>
                    <td>{r.sentence}</td><td>{appliesText(r.during)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <>
            <h2>No rules yet</h2>
            <p className="muted">Rules catch wrong numbers. For example: Green capex can never be larger than Total capex.</p>
            <p className="muted">You choose for each rule whether it applies during or after extraction.</p>
          </>
        )}
        <Suggestions fields={fields} found={suggested} busy={busy} onAdd={(s) => leaveForm(() => add(s))} />
      </section>
      <section className="swb-right" aria-label="Rule" ref={pane} tabIndex={-1}>
        {bare && (
          <>
            <h2>What happens next</h2>
            <p className="muted">{canEdit ? "Start with “New rule”. A schema also works without rules." : "A schema also works without rules."}</p>
          </>
        )}
        {side === "read" && chosen && (
          <>
            <h2>Rule</h2>
            <dl className="swb-details swb-rule">
              <div className="swb-wide"><dt>The rule reads</dt><dd>{chosen.sentence}</dd></div>
              <div className="swb-wide"><dt>Applies</dt><dd>{appliesText(chosen.during)}</dd></div>
              <div className="swb-wide"><dt>If it is broken</dt><dd>{chosen.during ? "ARP reads the report once more. If the rule is still broken, the value is kept, marked and sent to Review." : "The value is kept, marked and sent to Review."}</dd></div>
            </dl>
            {canEdit && !ownForm && <p className="muted">{FIXED}</p>}
            {canEdit && <div className="toolbar"><button type="button" className="secondary" onClick={() => show("edit", startForm)}>Edit rule</button></div>}
          </>
        )}
        {side === "delete" && chosen && (
          <>
            <h2>Delete this rule?</h2>
            <dl className="swb-details swb-rule"><div className="swb-wide"><dt>The rule reads</dt><dd>{chosen.sentence}</dd></div></dl>
            <p className="muted">The draft then has {rules.length === 1 ? "no rules" : countOf(rules.length - 1, "rule")}. Released versions keep their rules.</p>
            <div className="toolbar">
              <button type="button" className="danger-outline" disabled={busy} onClick={() => void save(withoutRule(fields, chosen), "Rule deleted.", fields)}>Delete rule</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => show(formChanged ? "edit" : "read", form)}>Keep it</button>
            </div>
          </>
        )}
        {(side === "new" || side === "edit") && (
          <>
            <h2>{side === "new" ? "New rule" : "Edit rule"}</h2>
            <form className="swb-form" noValidate onSubmit={(e) => { e.preventDefault(); void submit(); }}>
              <fieldset className="swb-inputs" disabled={busy}>
                {(side === "new" || ownForm) && <RuleInputs form={form} fields={fields} pickKind={side === "new"} onForm={setForm} />}
                <AppliesChoice during={form.during} onlyAfter={side === "new" || ownForm ? onlyAfter(form, fields) : false} onChange={(during) => setForm({ ...form, during })} />
              </fieldset>
              {checked.problem && (side === "new" || ownForm) ? <p className="error-text" role="alert">{checked.problem}</p> : (
                <div className="swb-reads">
                  <span className="swb-label">The rule reads</span>
                  <p>{(ownForm || side === "new" ? preview?.sentence : chosen?.sentence) ?? "—"}</p>
                </div>
              )}
              {side === "edit" && !ownForm && <p className="muted">{FIXED}</p>}
              {error && <p className="error-text" role="alert">{error}</p>}
              <div className="toolbar">
                <button type="submit" disabled={busy || ((side === "new" || !!ownForm) && !checked.ok)}>{side === "new" ? "Add rule" : "Save"}</button>
                <button type="button" className="secondary" disabled={busy} onClick={() => leaveForm(() => show("read"))}>Cancel</button>
                {side === "edit" && <button type="button" className="link-button swb-delete" disabled={busy} onClick={() => show("delete", form)}>Delete rule</button>}
              </div>
            </form>
          </>
        )}
      </section>
      {question}
    </div>
  );
}

/** Rules ARP suggests for the schema as it is now. A dropped one is not suggested again until the page is left. */
function useSuggestions(latest: DataPointSchema) {
  const [waiting, setWaiting] = useState<RuleSuggestion[] | null>(null);
  const [dropped, setDropped] = useState<RuleSuggestion[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const take = (s: RuleSuggestion) => setWaiting((all) => all?.filter((x) => x !== s) ?? null);
  const ask = async () => {
    setRunning(true);
    setError(null);
    try {
      setWaiting(openSuggestions(await api.suggestRules(latest), latest.fields, dropped));
    } catch (err) {
      setError(`Rule suggestions failed: ${apiMessage(err)}`);
    } finally {
      setRunning(false);
    }
  };
  return { waiting, running, error, ask: () => void ask(), take, drop: (s: RuleSuggestion) => { take(s); setDropped([...dropped, s]); } };
}

function Suggestions({ fields, found, busy, onAdd }: {
  fields: FieldDefinition[]; found: ReturnType<typeof useSuggestions>; busy: boolean; onAdd: (s: RuleSuggestion) => void;
}) {
  const { waiting, running, error, drop } = found;
  if (error) return <p className="error-text" role="alert">{error}</p>;
  if (running) return <p className="swb-line" role="status" data-tone="working">ARP looks for rules…</p>;
  if (!waiting) return null;
  if (!waiting.length) return <p className="swb-line" role="status">No more rules to suggest.</p>;
  return (
    <div className="wb-scroll swb-fields swb-suggested">
      <table className="plain-table" aria-label="Suggested rules">
        <thead><tr><th scope="col">Suggested rule</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
        <tbody>
          {waiting.map((s) => (
            <tr key={s.rule.rule_id}>
              <td>{ruleSentence(s.rule, s.field_id, [...fields, ...s.helper_fields])}</td>
              <td>
                <button type="button" className="link-button" disabled={busy} onClick={() => onAdd(s)}>Add</button>
                <button type="button" className="link-button" disabled={busy} onClick={() => drop(s)}>Drop</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
