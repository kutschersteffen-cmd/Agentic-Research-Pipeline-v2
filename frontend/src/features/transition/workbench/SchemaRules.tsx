import { Fragment, useState } from "react";
import { flushSync } from "react-dom";
import { isNoteOnly, LEVELS, ruleIdOf, schemaRules, type Level, type SchemaRule } from "../../../lib/fieldRules";
import { randomId } from "../../../lib/randomId";
import type { DataPointSchema, FieldDefinition, FormulaRule, RuleSuggestion, SchemaOverviewRow } from "../../../types";
import { Entry } from "./FieldDetails";
import { FormulaForm } from "./FormulaForm";
import { RuleFrame } from "./RuleFrame";
import { KindTabs, RuleInputs } from "./RuleInputs";
import { percentToFraction } from "../../../lib/monitoringLabels";
import { isNumber, plausibilityOf, STANDARD_LIMITS } from "../../../lib/schemaTemplate";
import { brokenText, brokenTextOf, checkForm, formOfRule, newRuleForm, previewOf, withoutRule, withRule, withSuggestion, withTyped, type RuleForm } from "./ruleForm";
import { Suggestions, useSuggestions } from "./RuleSuggestions";
import { NextSteps, SchemaHead } from "./SchemaHead";
import { choosable, countOf } from "./tables";
import { useGo, useSchemaLeave } from "./place";
import { useArrival } from "./useArrival";
import { useMayEdit, useSchemaWork } from "./useSchemaWork";
import { useSidePane } from "./useSidePane";
import { Icon } from "../../../components/Icon";

/** What the right side shows: the chosen rule, its form, the form of a new rule, or the question before a rule is deleted. */
type Side = "read" | "edit" | "new" | "delete" | "limit";

/** A rule, or the same rule in several activities: what a click on it opens, changes and deletes. */
export interface RuleRow { rule: SchemaRule; members: SchemaRule[]; sentence: string; /** In how many activities it is; 0 for a rule across them. */ acts: number; /** "All activities", "Across activities" or the activities it is for. */ appliesTo: string }
/** One line of the list. With several rows the activities differ, and it opens to them. Lines of one `group` are counted once in the head. */
export interface RuleLine { group: string; level: Level; sentence: string; note: string; rows: RuleRow[] }
/** The same for how far values may move from the year before; `percent` is empty for any amount. */
interface LimitRow { ids: string[]; name: string; sentence: string; percent: string }
export interface LimitLine { group: string; sentence: string; note: string; rows: LimitRow[] }
type Stored = { fields: FieldDefinition[]; id: string; said?: string };

/** For a schema with the same values for several activities: a rule can be for one of them, for all, or across them. The window that shows
 * the rules has the other views and the release itself, so their buttons are left out here. */
export interface RuleAreas {
  /** "Applies to" of a new rule. The first one is chosen at the start. */
  options: { id: string; name: string }[];
  /** "Show": All activities and each activity. */
  shows: { id: string; name: string }[];
  /** What the list shows for `show`: a rule that is the same in several activities is one line. */
  lines: (show: string, fields: FieldDefinition[]) => RuleLine[];
  /** The values with a limit of level 3 for `show`, and the names of those without one. */
  limits: (show: string, fields: FieldDefinition[]) => { lines: LimitLine[]; without: string[] };
  /** The fields a rule for `area` offers, named as the window names them. */
  fieldsOf: (area: string, fields: FieldDefinition[]) => FieldDefinition[];
  /** The area whose fields the form of a stored rule offers. */
  areaOf: (row: RuleRow) => string;
  /** The fields with the rule added, the id of (one of) the new rules, and what is said when it is stored. */
  add: (area: string, fields: FieldDefinition[], form: RuleForm) => Stored;
  addFormula: (area: string, fields: FieldDefinition[], holder: string, rule: FormulaRule) => Stored;
  /** The rules of `row` changed as the form of its first one says. */
  change: (fields: FieldDefinition[], form: RuleForm, row: RuleRow) => Stored;
  changeFormula: (fields: FieldDefinition[], holder: string, rule: FormulaRule, row: RuleRow) => Stored;
  /** The fields without the rules of a row. */
  remove: (fields: FieldDefinition[], members: SchemaRule[]) => FieldDefinition[];
  /** The fields `ids` may move by this fraction from the year before; null is any amount. */
  setLimit: (fields: FieldDefinition[], ids: string[], max: number | null) => FieldDefinition[];
}

/** What a broken rule of a level means for the person who reads the list. */
const LEVEL_HINTS: Record<Level, string> = {
  1: "What one value may be. A value that breaks it goes to a person.",
  2: "Values that have to fit together. A value that breaks it goes to a person.",
  3: "Only a warning at the value. Nobody has to act.",
};

const whereOf = (row: RuleRow) => (row.appliesTo === "All activities" ? `all ${row.acts} activities` : `${row.acts} activities: ${row.appliesTo}`);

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
  const rules = schemaRules(fields);
  const [shownArea, setShownArea] = useState(areas?.shows[0]?.id ?? "");
  const lines: RuleLine[] = areas ? areas.lines(shownArea, fields)
    : rules.map((r) => ({ group: ruleIdOf(r), level: r.level, sentence: r.sentence, note: "", rows: [{ rule: r, members: [r], sentence: r.sentence, acts: 1, appliesTo: "" }] }));
  const picked = lines.flatMap((l) => l.rows).find((r) => r.members.some((m) => ruleIdOf(m) === chosenId));
  const line = picked ?? lines[0]?.rows[0];
  const chosen = line?.rule;
  const [opened, setOpened] = useState<string[]>([]);
  const [limit, setLimit] = useState<LimitRow | null>(null); // the limit of level 3 that is being changed
  const old = side === "new" ? null : chosen ?? null;
  const formArea = side === "new" ? area : areas && line ? areas.areaOf(line) : "";
  const offered = areas ? areas.fieldsOf(formArea, fields) : fields;
  const ownForm = old && formOfRule(old, fields); // null for a rule without a form: it can only be deleted
  const startForm = side === "limit" && limit ? { ...newRuleForm("range"), max: limit.percent } : ownForm ?? newRuleForm(form.kind);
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
    if (areas && side === "new" && area !== shownArea) setShownArea(areas.shows[0].id); // where the new rule can be seen
    if (arrival.forRelease && old && ruleIdOf(old) === arrival.ruleId) go("release");
  };
  const submit = async () => {
    if (!checked.ok) return;
    if (areas && side === "new") await keep(areas.add(area, fields, form));
    else if (areas && line && line.members.length > 1) await keep(areas.change(fields, form, line));
    else await keep(withRule(fields, form, old, randomId()));
  };
  const submitFormula = (holder: string, rule: FormulaRule) =>
    void keep(!areas ? withTyped(fields, holder, rule, old) : old && line ? areas.changeFormula(fields, holder, rule, line) : areas.addFormula(area, fields, holder, rule));
  const percent = form.max.trim() ? Number(form.max) : null;
  const submitLimit = async () => {
    if (areas && limit) await save(areas.setLimit(fields, limit.ids, percent === null ? null : percentToFraction(percent)), limit.ids.length > 1 ? `Saved in ${limit.ids.length} activities.` : "Saved.");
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
  const plausibility = areas ? [] : plausibilityOf(fields);
  const limits = areas?.limits(shownArea, fields);
  const bare = !rules.length && !plausibility.length && !limits?.lines.length && side === "read";
  const counted = (level: Level) => new Set([...lines.filter((l) => l.level === level).map((l) => l.group), ...(level === 3 ? [...plausibility.map((l) => l.field_id), ...(limits?.lines ?? []).map((l) => l.group)] : [])]).size;
  const choose = (r: RuleRow) => choosable(side !== "new" && side !== "limit" && r === line, () => { if (r !== line || side !== "edit") leaveForm(() => { setChosenId(ruleIdOf(r.rule)); show("read"); }); });
  const changeLimit = (r: LimitRow) => canEdit && (
    <button type="button" className="link-button" aria-label={`Change the limit of ${r.name}`} onClick={() => leaveForm(() => { setLimit(r); show("limit", { ...newRuleForm("range"), max: r.percent }); })}>Change</button>
  );
  /** The line of values or rules that differ between the activities: it opens to one row each. */
  const differing = (l: RuleLine | LimitLine, open: boolean) => (
    <tr><td><button type="button" className="link-button swb-differ" aria-expanded={open} onClick={() => setOpened(open ? opened.filter((g) => g !== l.group) : [...opened, l.group])}>{l.sentence}</button> <span className="muted">· {l.note}</span></td></tr>
  );
  const noteOf = (l: { note: string }) => l.note && <span className="muted"> · {l.note}</span>;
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
        {areas && areas.shows.length > 1 && !bare && (
          <label className="swb-show"><span className="swb-label">Show</span>
            <select value={shownArea} onChange={(e) => { const next = e.target.value; leaveForm(() => { setShownArea(next); setArea(next); setChosenId(""); show("read"); }); }}>
              {areas.shows.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select></label>
        )}
        {error && (side === "read" || side === "delete") && <p className="error-text" role="alert">{error}</p>}
        {rules.length || plausibility.length || limits?.lines.length ? (
          <div className="wb-scroll swb-fields swb-rules">
            <table className="plain-table" aria-label="Rules">
              <thead className="visually-hidden"><tr><th scope="col">Rule</th></tr></thead>
              {LEVELS.map(([level, title]) => (
                <tbody key={level}>
                  <tr className="swb-group-row"><th scope="rowgroup">{title} <span className="muted">{counted(level)}</span>{areas && <small className="muted swb-level">{LEVEL_HINTS[level]}</small>}</th></tr>
                  {lines.filter((l) => l.level === level).map((l) => {
                    if (l.rows.length === 1) return <tr key={ruleIdOf(l.rows[0].rule)} {...choose(l.rows[0])}><td>{l.sentence}{noteOf(l)}</td></tr>;
                    const open = opened.includes(l.group);
                    return <Fragment key={l.group}>{differing(l, open)}{open && l.rows.map((r) => <tr key={ruleIdOf(r.rule)} className="swb-inner" {...choose(r)}><td>{r.sentence}</td></tr>)}</Fragment>;
                  })}
                  {level === 3 && plausibility.map(({ field_id, name, sentences }) => (
                    <tr key={field_id}><td>{sentences.map((s) => <Fragment key={s}>{s} </Fragment>)}{canEdit && <button type="button" className="link-button" aria-label={`Change the limits of ${name}`} onClick={() => go("", { fieldId: field_id, edit: true })}>Change</button>}</td></tr>
                  ))}
                  {level === 3 && limits?.lines.map((l) => {
                    if (l.rows.length === 1) return <tr key={l.group}><td>{l.sentence}{noteOf(l)} {changeLimit(l.rows[0])}</td></tr>;
                    const open = opened.includes(l.group);
                    return <Fragment key={l.group}>{differing(l, open)}{open && l.rows.map((r) => <tr key={r.ids[0]} className="swb-inner"><td>{r.sentence} {changeLimit(r)}</td></tr>)}</Fragment>;
                  })}
                </tbody>
              ))}
            </table>
          </div>
        ) : (
          <>
            <h2>No rules yet</h2>
            <p className="muted">Rules catch wrong numbers. For example: Green capex can never be larger than Total capex.</p>
            <p className="muted">If a value breaks a rule, ARP reads the report once more before a person sees it.</p>
          </>
        )}
        {!areas && fields.some(isNumber) && !bare && <p className="muted swb-standard">{STANDARD_LIMITS}</p>}
        {!!limits?.without.length && !bare && <p className="muted swb-standard">These may move by any amount from the year before: {limits.without.join(", ")}.</p>}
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
              <Entry label="The rule reads" wide>{line.sentence}</Entry>
              {areas && <Entry label="Applies to" wide>{line.appliesTo}</Entry>}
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
            <dl className="swb-details swb-rule"><Entry label="The rule reads" wide>{line.sentence}</Entry></dl>
            {line.acts > 1 && <p className="muted">It is deleted in {whereOf(line)}.</p>}
            <p className="muted">The draft then has {rules.length === line.members.length ? "no rules" : countOf(rules.length - line.members.length, "rule")}. Released versions keep their rules.</p>
            <div className="toolbar">
              <button type="button" className="danger-outline" disabled={busy} aria-busy={busy} onClick={() => void save(areas ? areas.remove(fields, line.members) : withoutRule(fields, chosen), line.acts > 1 ? `Rule deleted in ${line.acts} activities.` : "Rule deleted.", fields)}><Icon name="Remove" />Delete rule</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => show(formChanged && ownForm ? "edit" : "read", form)}>Keep it</button>
            </div>
          </>
        )}
        {(side === "new" || side === "edit") && (
          <>
            <h2>{side === "new" ? "New rule" : "Edit rule"}</h2>
            {side === "edit" && line && line.acts > 1 && <p className="muted">The change is saved in {whereOf(line)}.</p>}
            {side === "new" && <KindTabs form={form} busy={busy} onForm={setForm} />}
            {side === "new" && areas && areas.options.length > 1 && (
              <label><span className="swb-label">Applies to</span>
                <select value={area} onChange={(e) => { setArea(e.target.value); setForm(newRuleForm(form.kind)); }}>
                  {areas.options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select></label>
            )}
            {form.kind === "formula" ? (
              <FormulaForm {...frame} key={formArea} schema={areas ? { ...latest, fields: offered } : latest} old={old} form={form} onForm={setForm} onRule={submitFormula} />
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
        {side === "limit" && limit && (
          <>
            <h2>Change the limit</h2>
            {limit.ids.length > 1 && <p className="muted">The change is saved in {limit.ids.length} activities.</p>}
            <RuleFrame {...frame} ready={percent === null || percent >= 0} onSubmit={() => void submitLimit()}>
              <label><span className="swb-label">{limit.name} may move from the year before by at most, in %</span>
                <input inputMode="decimal" value={form.max} onChange={(e) => setForm({ ...form, max: e.target.value })} /></label>
              <p className="muted">Empty means any amount. A bigger change is only a warning at the value.</p>
            </RuleFrame>
          </>
        )}
      </section>
      {question}
    </div>
  );
}
