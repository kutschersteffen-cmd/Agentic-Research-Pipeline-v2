import { Fragment, useState } from "react";
import { flushSync } from "react-dom";
import { isNoteOnly, LEVELS, ruleIdOf, schemaRules, type SchemaRule } from "../../../lib/fieldRules";
import { randomId } from "../../../lib/randomId";
import type { DataPointSchema, FieldDefinition, RuleSuggestion, SchemaOverviewRow } from "../../../types";
import { Entry } from "./FieldDetails";
import { FormulaForm } from "./FormulaForm";
import { RuleFrame } from "./RuleFrame";
import { KindTabs, RuleInputs } from "./RuleInputs";
import { isNumber, plausibilityOf, STANDARD_LIMITS } from "../../../lib/schemaTemplate";
import { brokenText, brokenTextOf, checkForm, formOfRule, newRuleForm, previewOf, withoutRule, withRule, withSuggestion, type RuleForm } from "./ruleForm";
import { Suggestions, useSuggestions } from "./RuleSuggestions";
import { NextSteps, SchemaHead } from "./SchemaHead";
import { choosable, countOf } from "./tables";
import { useGo, useSchemaLeave } from "./place";
import { useArrival } from "./useArrival";
import { useMayEdit, useSchemaWork } from "./useSchemaWork";
import { useSidePane } from "./useSidePane";
import { Icon } from "../../../components/Icon";

/** What the right side shows: the chosen rule, its form, the form of a new rule, or the question before a rule is deleted. */
type Side = "read" | "edit" | "new" | "delete";

/** For a schema with the same values for several activities: a new rule can go to one of them or to all. The window that shows the rules has
 * the other views and the release itself, so their buttons are left out here. */
export interface RuleAreas {
  /** The first one is chosen at the start. */
  options: { id: string; name: string }[];
  /** The fields a new rule for `area` offers. */
  fieldsOf: (area: string, fields: FieldDefinition[]) => FieldDefinition[];
  /** The fields with the rule added, the id of (one of) the new rules, and what is said when it is stored. */
  add: (area: string, fields: FieldDefinition[], form: RuleForm) => { fields: FieldDefinition[]; id: string; said: string };
  /** "Show": All activities and each activity. */
  shows: { id: string; name: string }[];
  /** The rows the list shows for `show`: a rule that is the same in several activities is one row. */
  rows: (show: string, rules: SchemaRule[], fields: FieldDefinition[]) => RuleRow[];
  /** The limits the list shows for `show`, merged the same way. */
  limits: (show: string, fields: FieldDefinition[]) => LimitRow[];
  /** `form` saved for `old` and for the other rules of its row. */
  change: (fields: FieldDefinition[], form: RuleForm, old: SchemaRule, members: SchemaRule[]) => { fields: FieldDefinition[]; id: string; said?: string };
  /** The fields without the rules of a row. */
  remove: (fields: FieldDefinition[], members: SchemaRule[]) => FieldDefinition[];
  /** "All activities", "Across activities" or the activity a rule is for. */
  appliesTo: (rule: SchemaRule) => string;
}

/** One line of the list. Rows of one `group` are counted once in the head. */
export interface RuleRow { rule: SchemaRule; members: SchemaRule[]; group: string; note: string; sentence: string }
export interface LimitRow { field_id: string; name: string; sentences: string[]; group: string; note: string }

const FIXED = "This rule can be read and deleted here, not changed.";
const SAVED = "Saved. The rule applies from the next test.";

/** `#/transition/workbench/<schema id>/rules`: the rules of a schema, left the list, right the chosen one. Every change is stored at once;
 * the first change of a released schema makes its next version. */
export function SchemaRules({ stored, row, areas }: { stored: DataPointSchema; row: SchemaOverviewRow | undefined; areas?: RuleAreas }) {
  const arrival = useArrival();
  const [latest, setLatest] = useState(stored);
  const go = useGo(latest.schema_id);
  const { note, error, busy, setNote, setError, store } = useSchemaWork(latest);
  const [editing, setEditing] = useState(false); // `Edit` was pressed on a released schema
  const mayEdit = useMayEdit(latest.schema_id);
  const asked = arrival.edit && mayEdit && !latest.release_flag ? schemaRules(latest.fields).find((r) => ruleIdOf(r) === arrival.ruleId && formOfRule(r, latest.fields)) : undefined; // `Change the rule` of a test
  const [chosenId, setChosenId] = useState(arrival.ruleId ?? "");
  const [side, setSide] = useState<Side>(asked ? "edit" : "read");
  const [form, setForm] = useState<RuleForm>((asked && formOfRule(asked, latest.fields)) ?? newRuleForm("compare"));
  // For `Undo`: the fields before a rule was deleted, and what was stored then. It is offered only while nothing newer is stored.
  const [deleted, setDeleted] = useState<{ before: FieldDefinition[]; after: string } | null>(null);
  const { pane, moved } = useSidePane(error);
  // While something is being edited it keeps the content it started from, so the server can refuse to overwrite a newer one.
  if (stored !== latest && side === "read") setLatest(stored);

  const { fields } = latest;
  const [area, setArea] = useState(areas?.options[0]?.id ?? "");
  const inAreas = side === "new" && form.kind !== "formula" ? areas : undefined;
  const offered = inAreas ? inAreas.fieldsOf(area, fields) : fields;
  const rules = schemaRules(fields);
  const [shownArea, setShownArea] = useState(areas?.shows[0]?.id ?? "");
  const rows: RuleRow[] = areas ? areas.rows(shownArea, rules, fields) : rules.map((r) => ({ rule: r, members: [r], group: ruleIdOf(r), note: "", sentence: r.sentence }));
  const line = rows.find((r) => ruleIdOf(r.rule) === chosenId) ?? rows[0];
  const chosen = line?.rule;
  const members = line?.members ?? [];
  const old = side === "new" ? null : chosen ?? null;
  const ownForm = old && formOfRule(old, fields); // null for a rule without a form: it can only be deleted
  const startForm = ownForm ?? newRuleForm(form.kind);
  const formChanged = side !== "read" && JSON.stringify(form) !== JSON.stringify(startForm);
  const canEdit = mayEdit && (editing || !latest.release_flag);

  const show = (next: Side, content = newRuleForm("compare")) => { setSide(next); setForm(content); setError(null); moved(); if (next !== "read") setNote(null); };
  const { ask, question } = useSchemaLeave(formChanged, () => show("read"));
  /** Runs `then`, after the question when the open form holds input that is not saved. */
  const leaveForm = (then: () => void) => (formChanged ? ask(then) : then());

  /** Stores `next` and shows the chosen rule; `before` can be brought back with `Undo`. */
  const save = async (next: FieldDefinition[], said: string, before?: FieldDefinition[]) => {
    const saved = await store(next, said);
    if (!saved) return false;
    setDeleted(before ? { before, after: JSON.stringify(saved.fields) } : null);
    flushSync(() => show("read")); // closed before the way back to the release, which would ask whether to discard an open form
    return true;
  };
  const checked = checkForm(form, offered, old);
  const reads = previewOf(form, offered, old);
  /** Stores a new or changed rule and shows it, or goes back to the release that waits for it. */
  const keep = async (next: { fields: FieldDefinition[]; id: string; said?: string }) => {
    if (!(await save(next.fields, next.said ?? SAVED))) return;
    setChosenId(next.id);
    if (arrival.forRelease && old && ruleIdOf(old) === arrival.ruleId) go("release");
  };
  const submit = async () => {
    if (!checked.ok) return;
    if (inAreas) await keep(inAreas.add(area, fields, form));
    else if (areas && old && members.length > 1) await keep(areas.change(fields, form, old, members));
    else await keep(withRule(fields, form, old, randomId()));
  };
  const frame = {
    submit: side === "new" ? "Add rule" : "Save", busy, error, onCancel: () => leaveForm(() => show("read")), onDelete: side === "edit" ? () => show("delete", form) : undefined,
  };

  const suggested = useSuggestions(latest);
  const add = async (s: RuleSuggestion) => {
    const next = withSuggestion(fields, s);
    if (!(await save(next.fields, SAVED))) return;
    suggested.take(s);
    setChosenId(next.id);
  };

  const undo = deleted && deleted.after === JSON.stringify(fields) && (
    <button type="button" className="link-button" disabled={busy} aria-busy={busy} onClick={() => void save(deleted.before, "The rule is back.")}>Undo</button>
  );
  const holds = rules.length ? `${countOf(rules.length, "rule")} on ${countOf(fields.length, "field")}` : "no rules yet";
  const plausibility: LimitRow[] = areas ? areas.limits(shownArea, fields) : plausibilityOf(fields).map((l) => ({ ...l, group: l.field_id, note: "" }));
  const bare = !rules.length && !plausibility.length && side === "read";
  const shows = areas && rules.length > 0 && (
    <label className="swb-show"><span className="swb-label">Show</span>
      <select value={shownArea} onChange={(e) => leaveForm(() => { setShownArea(e.target.value); setArea(e.target.value); setChosenId(""); show("read"); })}>
        {areas.shows.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select></label>
  );
  return (
    <div className={bare ? "swb-split swb-split-wide" : "swb-split"}>
      <section className="swb-left" aria-label="Schema">
        <SchemaHead latest={latest} row={row} holds={holds} hint={canEdit && rules.length ? "Click a rule to change it." : ""} message={note && <>{note} {undo}</>}>
          {canEdit && <button type="button" disabled={busy} onClick={() => leaveForm(() => show("new"))}><Icon name="Add" />New rule</button>}
          {canEdit && <button type="button" className="secondary" disabled={busy || suggested.running} aria-busy={busy || suggested.running} onClick={suggested.ask}>Suggest rules</button>}
          {mayEdit && !canEdit && <button type="button" className="secondary" onClick={() => setEditing(true)}><Icon name="Edit" />Edit</button>}
          {!areas && <button type="button" className="secondary" onClick={() => go("")}>Fields</button>}
          {!areas && canEdit && <NextSteps latest={latest} quiet />}
        </SchemaHead>
        {shows}
        {error && (side === "read" || side === "delete") && <p className="error-text" role="alert">{error}</p>}
        {rules.length || plausibility.length ? (
          <div className="wb-scroll swb-fields swb-rules">
            <table className="plain-table" aria-label="Rules">
              <thead className="visually-hidden"><tr><th scope="col">Rule</th></tr></thead>
              {LEVELS.map(([level, title]) => {
                const inLevel = rows.filter((r) => r.rule.level === level);
                const limits = level === 3 ? plausibility : [];
                const counted = new Set([...inLevel.map((r) => r.group), ...limits.map((l) => l.group)]).size;
                return (
                  <tbody key={level}>
                    <tr className="swb-group-row"><th scope="rowgroup">{title} <span className="muted">{counted}</span></th></tr>
                    {inLevel.map((row) => (
                      <tr key={ruleIdOf(row.rule)} {...choosable(side !== "new" && row.rule === chosen, () => { if (row.rule !== chosen || side !== "edit") leaveForm(() => { setChosenId(ruleIdOf(row.rule)); show("read"); }); })}><td>{row.sentence}{row.note && <span className="muted"> · {row.note}</span>}</td></tr>
                    ))}
                    {limits.map(({ field_id, name, sentences, note }) => (
                      <tr key={field_id}><td>{sentences.map((s) => <Fragment key={s}>{s} </Fragment>)}{note && <span className="muted">· {note} </span>}{canEdit && <button type="button" className="link-button" aria-label={`Change the limits of ${name}`} onClick={() => go("", { fieldId: field_id, edit: true })}>Change</button>}</td></tr>
                    ))}
                  </tbody>
                );
              })}
            </table>
          </div>
        ) : (
          <>
            <h2>No rules yet</h2>
            <p className="muted">Rules catch wrong numbers. For example: Green capex can never be larger than Total capex.</p>
            <p className="muted">If a value breaks a rule, ARP reads the report once more before a person sees it.</p>
          </>
        )}
        {fields.some(isNumber) && !bare && <p className="muted swb-standard">{STANDARD_LIMITS}</p>}
        <Suggestions fields={fields} found={suggested} busy={busy} onAdd={(s) => leaveForm(() => void add(s))} />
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
              <Entry label="The rule reads" wide>{line?.sentence ?? chosen.sentence}</Entry>
              {areas && <Entry label="Applies to" wide>{members.length > 1 ? "All activities" : areas.appliesTo(chosen)}</Entry>}
              <Entry label="If it is broken" wide>{brokenText(chosen.during, isNoteOnly(chosen, fields))}</Entry>
            </dl>
            {canEdit && !ownForm && <p className="muted">{FIXED}</p>}
            {canEdit && (
              <div className="toolbar">
                {ownForm ? <button type="button" className="secondary" onClick={() => show("edit", startForm)}><Icon name="Edit" />Edit rule</button>
                  : <button type="button" className="link-button swb-delete" onClick={() => show("delete")}>Delete rule</button>}
              </div>
            )}
          </>
        )}
        {side === "delete" && chosen && (
          <>
            <h2>Delete this rule?</h2>
            <dl className="swb-details swb-rule"><Entry label="The rule reads" wide>{line?.sentence ?? chosen.sentence}</Entry></dl>
            {members.length > 1 && <p className="muted">It is deleted in all {members.length} activities.</p>}
            <p className="muted">The draft then has {rules.length === 1 ? "no rules" : countOf(rules.length - 1, "rule")}. Released versions keep their rules.</p>
            <div className="toolbar">
              <button type="button" className="danger-outline" disabled={busy} aria-busy={busy} onClick={() => void save(areas ? areas.remove(fields, members) : withoutRule(fields, chosen), members.length > 1 ? `Rule deleted in ${members.length} activities.` : "Rule deleted.", fields)}><Icon name="Remove" />Delete rule</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => show(formChanged && ownForm ? "edit" : "read", form)}>Keep it</button>
            </div>
          </>
        )}
        {(side === "new" || side === "edit") && (
          <>
            <h2>{side === "new" ? "New rule" : "Edit rule"}</h2>
            {side === "edit" && members.length > 1 && form.kind !== "formula" && <p className="muted">The change is saved in all {members.length} activities.</p>}
            {side === "new" && <KindTabs form={form} busy={busy} onForm={setForm} />}
            {inAreas && (
              <label><span className="swb-label">Applies to</span>
                <select value={area} onChange={(e) => { setArea(e.target.value); setForm(newRuleForm(form.kind)); }}>
                  {inAreas.options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select></label>
            )}
            {form.kind === "formula" ? (
              <FormulaForm {...frame} schema={latest} old={old} form={form} onForm={setForm} onRule={(next) => void keep(next)} />
            ) : (
              <RuleFrame {...frame} ready={checked.ok} onSubmit={() => void submit()}>
                <RuleInputs form={form} fields={offered} onForm={setForm} />
                <p className="muted">{brokenTextOf(form, offered)}</p>
                {checked.problem ? <p className="error-text" role="alert">{checked.problem}</p> : (
                  <div className="swb-reads">
                    <span className="swb-label">The rule reads</span>
                    <p>{reads?.sentence ?? "—"}</p>
                  </div>
                )}
              </RuleFrame>
            )}
          </>
        )}
      </section>
      {question}
    </div>
  );
}
