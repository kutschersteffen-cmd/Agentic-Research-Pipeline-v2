import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiMessage, isNotFound } from "../../../lib/apiError";
import { WORKBENCH, schemaPath } from "../../../lib/schemaAddress";
import type { DataPointSchema, SchemaOverviewRow } from "../../../types";
import { PreviewHitsButton } from "../../data_hub/definitions/PreviewHitsButton";
import { fieldTags, schemaChanges } from "../../data_hub/definitions/schemaEdit";
import { FieldDetails } from "./FieldDetails";
import { FieldEditor } from "./FieldEditor";
import { deletionBlocked, EMPTY_FORM, formOf, missingLabel, sameForm, withField, type FieldForm } from "./fieldForm";
import { settingsProblem, typeBlocked, type Problem } from "./fieldSettings";
import { FieldTable } from "./FieldTable";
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
import { useSidePane } from "./useSidePane";
import { Icon } from "../../../components/Icon";

/** What the right side shows: the chosen field, its form, the form of a new field, or the question before a field is deleted. */
type Side = "read" | "edit" | "new" | "delete";

function workNote(latest: DataPointSchema, from: number | undefined): string {
  const next = (latest.version ?? 1) + 1;
  return latest.release_flag
    ? `Draft v${next}. Runs keep using v${latest.version} until you release v${next}.`
    : `These are the fields of v${from}. Save draft makes them the new draft.`;
}

/** One schema: its fields on the left, the chosen field or its form on the right. `part` is one of its other screens: `versions`, `rules`, `test` or `release`. */
export function SchemaView({ schemaId, part, row }: { schemaId: string; part: string | undefined; row: SchemaOverviewRow | undefined }) {
  const latest = useLatest(schemaId);
  if (latest.data && part === "test") return <SchemaTest key={latest.data.version} schema={latest.data} />;
  if (latest.data && part === "release") return <SchemaRelease latest={latest.data} />;
  if (latest.data && part === "rules") return <SchemaRules stored={latest.data} row={row} />;
  if (latest.data) return <LoadedSchema stored={latest.data} part={part} row={row} />;
  if (latest.isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (!isNotFound(latest.error)) return <p className="error-text" role="alert">{apiMessage(latest.error)}</p>;
  return <p>No schema {schemaId}. <a href={`#${WORKBENCH}`}>Show all schemas</a></p>;
}

function LoadedSchema({ stored, part, row }: { stored: DataPointSchema; part: string | undefined; row: SchemaOverviewRow | undefined }) {
  const navigate = useNavigate();
  const arrival = useArrival();
  const [latest, setLatest] = useState(stored);
  const { shown, work, note, error, busy, setError, start, drop, keep, store, refresh } = useSchemaWork(latest, arrival.note);
  const mayEdit = useMayEdit(latest.schema_id);
  const asked = latest.fields.find((f) => f.field_id === arrival.fieldId); // `Change the field` of a test
  const opens = !!asked && !!arrival.edit && mayEdit && !latest.release_flag;
  const [fieldId, setFieldId] = useState((asked ?? latest.fields[0])?.field_id ?? "");
  const [side, setSide] = useState<Side>(opens ? "edit" : "read");
  const [form, setForm] = useState<FieldForm>(opens ? formOf(asked) : EMPTY_FORM);
  const [missing, setMissing] = useState<string | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const { pane, moved } = useSidePane(error);
  const left = useKeepFocus(null, !!arrival.made);
  // While something is being edited it keeps the content it started from, so the server can refuse to overwrite a newer one.
  if (stored !== latest && side === "read" && !work) setLatest(stored);

  const field = shown.fields.find((f) => f.field_id === fieldId) ?? shown.fields[0];
  const before = useEarlier(latest.schema_id, latest.release_flag ? null : (latest.version ?? 1) - 1).data;
  const compared = latest.release_flag ? work && latest : before;
  const tags = useMemo(() => (compared ? fieldTags(schemaChanges(compared, shown)) : undefined), [compared, shown]);

  const formOpen = side === "edit" || side === "new";
  // The question before a field is deleted keeps what was typed, so `Keep it` can go back to it.
  const formChanged = side !== "read" && !sameForm(form, side !== "new" && field ? formOf(field) : EMPTY_FORM);
  const unsaved = formChanged || !!work?.changed;

  const show = (next: Side, content = EMPTY_FORM) => { setSide(next); setForm(content); setMissing(null); setProblem(null); setError(null); moved(); };
  const dropWork = () => { drop(); show("read"); };
  const { ask, question } = useLeaveQuestion(unsaved, dropWork);
  /** Runs `then`, after the question when the open form holds input that is not saved. */
  const leaveForm = (then: () => void) => (formChanged ? ask(then) : then());

  /** Chooses a field; in a next version its form opens at once. */
  const choose = (schema: DataPointSchema, id: string, editing: boolean) => {
    const chosen = schema.fields.find((f) => f.field_id === id) ?? schema.fields[0];
    setFieldId(chosen?.field_id ?? "");
    if (editing && chosen) show("edit", formOf(chosen)); else show("read");
  };
  const startWork = (from: DataPointSchema) => { start(from); choose(from, fieldId, true); };

  const edited = side === "edit" && field ? field : null;
  /** Hands the fields with the open form's content to `save`, unless an input is still empty or wrong. */
  const submit = async (save: typeof keep) => {
    const label = missingLabel(form);
    const wrong = label ? null : settingsProblem(form);
    const blocked = edited && typeBlocked(edited, form, shown.fields);
    setMissing(label);
    setProblem(wrong);
    setError(blocked);
    if (label || wrong || blocked) return;
    const fields = withField(shown, edited, form);
    if (!(await save(fields))) return;
    if (side === "new") setFieldId(fields[fields.length - 1].field_id);
    show("read");
  };
  const saveWork = async () => {
    if (formChanged) await submit(store);
    else if (await store(shown.fields)) show("read");
  };
  const askDelete = () => {
    const why = field && deletionBlocked(field, shown.fields);
    if (why) setError(why); else show("delete", form);
  };
  const remove = async () => { if (await keep(shown.fields.filter((f) => f !== field))) show("read"); };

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
  const savable = side !== "delete" && (unsaved || shown.version !== latest.version);
  return (
    <div className="swb-split">
      <section className="swb-left" aria-label="Schema" ref={left} tabIndex={-1}>
        <SchemaHead latest={latest} row={row} holds={countOf(latest.fields.length, "field")} hint={latest.description} message={message}>
          {mayEdit && (work || !latest.release_flag) && <button type="button" className="secondary" disabled={busy} onClick={() => leaveForm(() => show("new"))}><Icon name="Add" />Add field</button>}
          {work ? (
            <>
              <button type="button" disabled={busy || !savable} aria-busy={busy} onClick={() => void saveWork()}><Icon name="Save" />Save draft</button>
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
        {error && !formOpen && <p className="error-text" role="alert">{error}</p>}
        <FieldTable
          fields={shown.fields} chosen={side === "new" ? undefined : field?.field_id} tags={tags}
          onChoose={(id) => { if (id !== field?.field_id || side !== "edit") leaveForm(() => choose(shown, id, !!work)); }}
        />
      </section>
      <section className="swb-right" aria-label="Field" ref={pane} tabIndex={-1}>
        {side === "delete" && field && (
          <>
            <h2>Delete this field?</h2>
            <p>{field.name}</p>
            <p className="muted">Released versions keep their fields.</p>
            <div className="toolbar">
              <button type="button" className="danger-outline" disabled={busy} aria-busy={busy} onClick={() => void remove()}><Icon name="Remove" />Delete field</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => (formChanged ? show("edit", form) : show("read"))}>Keep it</button>
            </div>
          </>
        )}
        {side === "read" && field && (
          <>
            {mayEdit && (work || !latest.release_flag) && <div className="toolbar"><button type="button" className="secondary" onClick={() => show("edit", formOf(field))}><Icon name="Edit" />Edit field</button></div>}
            <h2>{field.name}</h2>
            <FieldDetails field={field} fields={shown.fields} />
          </>
        )}
        {formOpen && (
          <>
            <h2>{side === "new" ? "New field" : "Edit field"}</h2>
            <FieldEditor
              key={side === "new" ? "new" : field?.field_id} field={edited} fields={shown.fields}
              form={form} onForm={(next) => { setForm(next); setMissing(null); setProblem(null); }} missing={missing} problem={problem} busy={busy} onSubmit={() => void submit(keep)}
              preview={<PreviewHitsButton schemaId={latest.schema_id} version={latest.version ?? 1} keywords={form.seed_keywords} exclude={form.exclusion_keywords} docTypes={form.doc_types} />}
            >
              {error && <p className="error-text" role="alert">{error}</p>}
              <div className="toolbar">
                <button type="submit" disabled={busy} aria-busy={busy}>{side === "new" ? "Add field" : "Save"}</button>
                <button type="button" className="secondary" disabled={busy} onClick={() => leaveForm(() => show("read"))}>Cancel</button>
                {side === "edit" && <button type="button" className="link-button swb-delete" disabled={busy} onClick={askDelete}>Delete field</button>}
              </div>
            </FieldEditor>
          </>
        )}
      </section>
      {question}
    </div>
  );
}
