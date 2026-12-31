import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Question } from "../../../components/ui/Modal";
import { apiMessage, isNotFound } from "../../../lib/apiError";
import { WORKBENCH, schemaPath } from "../../../lib/schemaAddress";
import type { DataPointSchema, FieldDefinition, SchemaOverviewRow } from "../../../types";
import { PreviewHitsButton } from "../../data_hub/definitions/PreviewHitsButton";
import { fieldTags, schemaChanges } from "../../data_hub/definitions/schemaEdit";
import { FieldDetails } from "./FieldDetails";
import { FieldEditor } from "./FieldEditor";
import { applyForm, deletionBlocked, EMPTY_FORM, formOf, missingLabel, sameForm, withField, type FieldForm } from "./fieldForm";
import { incompleteFields, openEntries } from "../../../lib/schemaTemplate";
import { settingsProblem, typeBlocked, type Problem } from "./fieldSettings";
import { FieldTable } from "./FieldTable";
import { FieldWindow } from "./FieldWindow";
import { useEarlier, useLatest } from "./queries";
import { NextSteps, SchemaHead } from "./SchemaHead";
import { SchemaRelease } from "./SchemaRelease";
import { SchemaRules } from "./SchemaRules";
import { SchemaTest } from "./SchemaTest";
import { countOf } from "./tables";
import { SchemaVersions } from "./SchemaVersions";
import { useArrival } from "./useArrival";
import { useKeepFocus } from "./useKeepFocus";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { useMayEdit, useSchemaWork } from "./useSchemaWork";
import { Icon } from "../../../components/Icon";

/** What the window over the list shows: the chosen field, its form, the form of a new field, or the question before a field is deleted. */
type Shows = "read" | "edit" | "new" | "delete";

function workNote(latest: DataPointSchema, from: number | undefined): string {
  const next = (latest.version ?? 1) + 1;
  return latest.release_flag
    ? `Draft v${next}. Runs keep using v${latest.version} until you release v${next}.`
    : `These are the fields of v${from}. Save draft makes them the new draft.`;
}

/** One schema: the list of its fields; a click opens a field in a window. `part` is one of its other screens: `versions`, `rules`, `test` or `release`. */
export function SchemaView({ schemaId, part, row }: { schemaId: string; part: string | undefined; row: SchemaOverviewRow | undefined }) {
  const latest = useLatest(schemaId);
  if (latest.data && part === "test") return <SchemaTest key={latest.data.version} schema={latest.data} />;
  if (latest.data && part === "release") return <SchemaRelease latest={latest.data} />;
  if (latest.data && part === "rules") return <SchemaRules stored={latest.data} row={row} />;
  if (latest.data) return <LoadedSchema stored={latest.data} part={part} row={row} />;
  if (latest.isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (!isNotFound(latest.error)) return <p className="error-text" role="alert">{apiMessage(latest.error)}</p>;
  return <p>No schema {schemaId}. <a href={`#${WORKBENCH}?list=schemas`}>Show all schemas</a></p>;
}

function LoadedSchema({ stored, part, row }: { stored: DataPointSchema; part: string | undefined; row: SchemaOverviewRow | undefined }) {
  const navigate = useNavigate();
  const arrival = useArrival();
  const [latest, setLatest] = useState(stored);
  const { shown, work, note, error, busy, setError, start, drop, keep, store, refresh } = useSchemaWork(latest, arrival.note);
  const mayEdit = useMayEdit(latest.schema_id);
  const asked = latest.fields.find((f) => f.field_id === arrival.fieldId); // `Change the field` of a test
  const opens = !!asked && !!arrival.edit && mayEdit && !latest.release_flag;
  const [fieldId, setFieldId] = useState(asked?.field_id); // the field that is or was open
  const [side, setSide] = useState<Shows | null>(asked ? (opens ? "edit" : "read") : null);
  const [form, setForm] = useState<FieldForm>(opens ? formOf(asked) : EMPTY_FORM);
  const [missing, setMissing] = useState<string | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const left = useKeepFocus(null, !!arrival.made);
  // While something is being edited it keeps the content it started from, so the server can refuse to overwrite a newer one.
  if (stored !== latest && (!side || side === "read") && !work) setLatest(stored);

  const at = shown.fields.findIndex((f) => f.field_id === fieldId);
  const field = at < 0 ? undefined : shown.fields[at];
  const before = useEarlier(latest.schema_id, latest.release_flag ? null : (latest.version ?? 1) - 1).data;
  const compared = latest.release_flag ? work && latest : before;
  const tags = useMemo(() => (compared ? fieldTags(schemaChanges(compared, shown)) : undefined), [compared, shown]);

  const formOpen = side === "edit" || side === "new";
  // The question before a field is deleted keeps what was typed, so `Keep it` can go back to it.
  const formChanged = !!side && side !== "read" && !sameForm(form, side !== "new" && field ? formOf(field) : EMPTY_FORM);
  const unsaved = formChanged || !!work?.changed;

  const show = (next: Shows | null, content = EMPTY_FORM) => { setSide(next); setForm(content); setMissing(null); setProblem(null); setError(null); };
  const dropWork = () => { drop(); show(null); };
  const { ask, question } = useLeaveQuestion(unsaved, dropWork);
  /** Runs `then`, after the question when the open form holds input that is not saved. Not during a save: that closes the window itself. */
  const leaveForm = (then: () => void) => {
    if (busy) return;
    if (formChanged) ask(then); else then();
  };
  const closeWindow = () => leaveForm(() => show(null));

  /** Opens a field in the window; in a next version its form at once. */
  const open = (chosen: FieldDefinition, editing = !!work) => {
    setFieldId(chosen.field_id);
    show(editing ? "edit" : "read", editing ? formOf(chosen) : EMPTY_FORM);
  };
  const startWork = (from: DataPointSchema) => { start(from); show(null); };
  /** From reading a field to its form; a released schema gets its next version with it. */
  const editField = (chosen: FieldDefinition) => {
    if (latest.release_flag && !work) start(latest);
    open(chosen, true);
  };

  // When the window or a button that had the focus is gone, the keyboard goes on from the row of the field that was open.
  const arrived = useRef(true);
  useEffect(() => {
    if (!arrived.current && !side && document.activeElement === document.body) (left.current?.querySelector<HTMLElement>("[aria-selected=true]") ?? left.current)?.focus();
    arrived.current = false;
  }, [side, work, left]);

  const itemOf = (typeId: string) => shown.object_types?.find((t) => t.type_id === typeId)?.name.split(",")[0] ?? "item";
  const itemName = field?.object_type && side !== "new" ? itemOf(field.object_type) : null;
  const incomplete = useMemo(() => incompleteFields(shown.fields).map(({ field: f }) => f), [shown]);
  const [onlyOpen, setOnlyOpen] = useState(false);
  const listed = onlyOpen && incomplete.length ? incomplete : shown.fields;

  const edited = side === "edit" && field ? field : null;
  /** Takes over the open form's content, unless an input is still empty or wrong. */
  const submit = async () => {
    const label = missingLabel(form);
    const wrong = label ? null : settingsProblem(form);
    const blocked = edited && typeBlocked(edited, form, shown.fields);
    setMissing(label);
    setProblem(wrong);
    setError(blocked);
    if (label || wrong || blocked) return;
    const fields = withField(shown, edited, form);
    if (!(await keep(fields))) return;
    if (side === "new") setFieldId(fields[fields.length - 1].field_id);
    show(null); // before the way back to the release, which would ask whether to discard an open form
    if (arrival.forRelease && edited?.field_id === arrival.fieldId) void navigate(`${schemaPath(latest.schema_id)}/release`);
  };
  const askDelete = () => {
    const why = field && deletionBlocked(field, shown.fields);
    if (why) setError(why); else show("delete", form);
  };
  const remove = async () => { if (await keep(shown.fields.filter((f) => f !== field))) show(null); };

  if (part === "versions") {
    const back = () => void navigate(schemaPath(latest.schema_id));
    return (
      <SchemaVersions
        latest={latest} mayEdit={mayEdit} generated={row?.workspace === "R&D Lab"}
        onEdit={(from) => { startWork(from); back(); }} onBack={back} onRegenerated={() => { void refresh(); back(); }}
      />
    );
  }

  const message = side === "new" ? "The new field is added at the end of the list." : work ? workNote(latest, work.schema.version) : note;
  const savable = unsaved || shown.version !== latest.version;
  return (
    <>
      <section className="swb-left swb-only" aria-label="Schema" ref={left} tabIndex={-1}>
        <SchemaHead latest={latest} row={row} holds={countOf(latest.fields.length, "field")} hint={latest.description} message={message}>
          {mayEdit && (work || !latest.release_flag) && <button type="button" className="secondary" disabled={busy} onClick={() => show("new")}><Icon name="Add" />Add field</button>}
          {work ? (
            <>
              <button type="button" disabled={busy || !savable} aria-busy={busy} onClick={() => void store(shown.fields)}><Icon name="Save" />Save draft</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => (unsaved ? ask(dropWork) : dropWork())}>Cancel</button>
            </>
          ) : (
            <>
              {mayEdit && latest.release_flag && <button type="button" className="secondary" onClick={() => startWork(latest)}><Icon name="Edit" />Edit</button>}
              <button type="button" className="secondary" onClick={() => void navigate(`${schemaPath(latest.schema_id)}/rules`)}>Rules</button>
              {mayEdit && <NextSteps latest={latest} />}
              <button type="button" className="secondary" onClick={() => void navigate(`${schemaPath(latest.schema_id)}/versions`)}><Icon name="History" />Versions and use</button>
            </>
          )}
        </SchemaHead>
        {error && !side && <p className="error-text" role="alert">{error}</p>}
        {incomplete.length > 0 && (
          <div className="swb-incomplete">
            <span data-tone="ready">{incomplete.length} of {countOf(shown.fields.length, "field")} {incomplete.length === 1 ? "misses" : "miss"} something the template asks for.</span>
            <div className="seg" role="group" aria-label="Fields shown">
              <button type="button" aria-pressed={!onlyOpen} onClick={() => setOnlyOpen(false)}>All {shown.fields.length}</button>
              <button type="button" aria-pressed={onlyOpen} onClick={() => setOnlyOpen(true)}>Incomplete {incomplete.length}</button>
            </div>
          </div>
        )}
        <FieldTable fields={listed} chosen={field?.field_id} tags={tags} asks itemOf={itemOf} onChoose={open} />
      </section>
      {side === "delete" && field && (
        <Question title="Delete this field?" onNo={() => { if (!busy) show("edit", form); }} foot={(
          <>
            <button type="button" className="secondary" disabled={busy} onClick={() => show("edit", form)}>Keep it</button>
            <button type="button" className="danger-outline" disabled={busy} aria-busy={busy} onClick={() => void remove()}><Icon name="Remove" />Delete field</button>
          </>
        )}>
          <p>{field.name}</p>
          <p className="muted">Released versions keep their fields.</p>
          {error && <p className="error-text" role="alert">{error}</p>}
        </Question>
      )}
      {(formOpen || side === "read") && (field || side === "new") && (
        <FieldWindow
          title={side === "new" || !field ? "New field" : field.name} editing={formOpen}
          place={side === "new" ? null : { at: at + 1, of: shown.fields.length }}
          onStep={(by) => leaveForm(() => open(shown.fields[at + by], side === "edit"))}
          onClose={closeWindow}
        >
          {side === "read" && field && (
            <>
              <FieldDetails field={field} fields={shown.fields} item={itemName} />
              {mayEdit && <div className="toolbar"><button type="button" className="secondary" onClick={() => editField(field)}><Icon name="Edit" />Edit field</button></div>}
            </>
          )}
          {formOpen && (
            <FieldEditor
              key={side === "new" ? "new" : field?.field_id} field={edited} fields={shown.fields} item={itemName}
              gaps={edited ? openEntries(applyForm(edited, form)) : []}
              form={form} onForm={(next) => { setForm(next); setMissing(null); setProblem(null); }} missing={missing} problem={problem} busy={busy} onSubmit={() => void submit()}
              preview={<PreviewHitsButton schemaId={latest.schema_id} version={latest.version ?? 1} keywords={form.seed_keywords} exclude={form.exclusion_keywords} docTypes={form.doc_types} />}
            >
              <div className="toolbar">
                {error && <p className="error-text" role="alert">{error}</p>}
                {side === "edit" && <button type="button" className="link-button swb-delete" disabled={busy} onClick={askDelete}>Delete field</button>}
                <button type="button" className="secondary" disabled={busy} onClick={closeWindow}>Cancel</button>
                <button type="submit" disabled={busy} aria-busy={busy}>{side === "new" ? "Add field" : "Save"}</button>
              </div>
            </FieldEditor>
          )}
        </FieldWindow>
      )}
      {question}
    </>
  );
}
