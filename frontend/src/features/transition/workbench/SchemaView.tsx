import { useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { apiMessage, isNotFound } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import type { DataPointSchema, FieldDefinition, SchemaOverviewRow } from "../../../types";
import { PreviewHitsButton } from "../../data_hub/definitions/PreviewHitsButton";
import { fieldTags, RULEBOOK_SCHEMA_ID, schemaChanges } from "../../data_hub/definitions/schemaEdit";
import { FieldDetails } from "./FieldDetails";
import { FieldEditor } from "./FieldEditor";
import { applyForm, deletionBlocked, EMPTY_FORM, formOf, missingLabel, newField, sameForm, type FieldForm } from "./fieldForm";
import { FieldTable } from "./FieldTable";
import { saveDraft, useLatest, useVersion } from "./queries";
import { SchemaVersions } from "./SchemaVersions";
import { WORKSPACE_NAMES } from "./tables";
import { useLeaveQuestion } from "./useLeaveQuestion";

/** What the right side shows: the chosen field, its form, the form of a new field, or the question before a field is deleted. */
type Side = "read" | "edit" | "new" | "delete";

/** A next version that is still only in the browser: `schema` is its content, `from` the version it started from. */
interface Work { schema: DataPointSchema; from: number; changed: boolean }

const plural = (n: number) => `${n} ${n === 1 ? "field" : "fields"}`;

/** `v2 · draft · 3 fields`, for a released or read-only schema also where it is used. */
function headLine(schema: DataPointSchema, row: SchemaOverviewRow | undefined): string {
  const parts = [`v${schema.version}`, schema.release_flag ? "released" : "draft", plural(schema.fields.length)];
  if (schema.schema_id === RULEBOOK_SCHEMA_ID) parts[1] = "read-only";
  if (parts[1] !== "draft" && row) parts.push(`used in ${WORKSPACE_NAMES[row.workspace]}`);
  return parts.join(" · ");
}

function workNote(latest: DataPointSchema, work: Work): string {
  const next = (latest.version ?? 1) + 1;
  return latest.release_flag
    ? `Draft v${next}. Runs keep using v${latest.version} until you release v${next}.`
    : `These are the fields of v${work.from}. Save draft makes them the new draft.`;
}

/** One schema: its fields on the left, the chosen field or its form on the right. `#/transition/workbench/<id>/versions` shows its versions instead. */
export function SchemaView({ schemaId, part, row }: { schemaId: string; part: string | undefined; row: SchemaOverviewRow | undefined }) {
  const latest = useLatest(schemaId);
  if (latest.data) return <LoadedSchema latest={latest.data} part={part} row={row} />;
  if (latest.isPending) return <p className="muted" role="status">Loading…</p>;
  if (!isNotFound(latest.error)) return <p className="error-text" role="alert">{apiMessage(latest.error)}</p>;
  return <p>No schema {schemaId}. <a href="#/transition/workbench">Show all schemas</a></p>;
}

function LoadedSchema({ latest, part, row }: { latest: DataPointSchema; part: string | undefined; row: SchemaOverviewRow | undefined }) {
  const me = useMe();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [work, setWork] = useState<Work | null>(null);
  const [fieldId, setFieldId] = useState(latest.fields[0]?.field_id ?? "");
  const [side, setSide] = useState<Side>("read");
  const [form, setForm] = useState<FieldForm>(EMPTY_FORM);
  const [missing, setMissing] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);

  const schemaId = latest.schema_id;
  const address = `/transition/workbench/${encodeURIComponent(schemaId)}`;
  const toOldPage = () => void navigate(`/definitions/extraction/${encodeURIComponent(schemaId)}`); // rules, test and release until their screens are here
  const shown = work?.schema ?? latest;
  const field = shown.fields.find((f) => f.field_id === fieldId) ?? shown.fields[0];
  const mayEdit = !!me && me.role !== "viewer" && schemaId !== RULEBOOK_SCHEMA_ID;
  const writable = mayEdit && (!!work || !latest.release_flag);

  const before = useVersion(schemaId, latest.release_flag ? null : (latest.version ?? 1) - 1).data;
  const compared = latest.release_flag ? work && latest : before;
  const tags = useMemo(() => (compared ? fieldTags(schemaChanges(compared, shown)) : undefined), [compared, shown]);

  const formOpen = side === "edit" || side === "new";
  const formChanged = formOpen && !sameForm(form, side === "edit" && field ? formOf(field) : EMPTY_FORM);
  const close = (next: Side = "read") => { setSide(next); setMissing(null); setError(null); };
  const dropWork = () => { setWork(null); close(); };
  const unsaved = formChanged || !!work?.changed;
  const { ask, question } = useLeaveQuestion(unsaved, dropWork);
  /** Runs `then`, after the question when the open form holds input that is not saved. */
  const leaveForm = (then: () => void) => (formChanged ? ask(then) : then());

  const openForm = (next: "edit" | "new", content: FieldForm) => { close(next); setForm(content); };
  const choose = (id: string) => {
    if (id === field?.field_id && side === "edit") return;
    leaveForm(() => {
      setFieldId(id);
      const chosen = shown.fields.find((f) => f.field_id === id);
      if (work && chosen) openForm("edit", formOf(chosen)); else close();
    });
  };
  const startWork = (from: DataPointSchema) => {
    setWork({ schema: from, from: from.version ?? 1, changed: false });
    setNote(null);
    const first = from.fields.find((f) => f.field_id === fieldId) ?? from.fields[0];
    if (first) { setFieldId(first.field_id); openForm("edit", formOf(first)); }
  };

  async function store(schema: DataPointSchema) {
    setBusy(true);
    setError(null);
    try {
      const saved = await saveDraft(latest, schema);
      client.setQueryData(["schema", schemaId, "latest"], saved);
      void client.invalidateQueries({ queryKey: ["schema", schemaId, "versions"] });
      void client.invalidateQueries({ queryKey: ["schema-overview"] });
      setWork(null);
      close();
      setNote((saved.version ?? 1) > 1 ? "Saved. Changed fields are marked." : "Saved.");
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  /** The content with `fields`: a draft is stored at once, a next version stays in the browser until `Save draft`. */
  const keep = async (fields: FieldDefinition[]) => {
    const schema = { ...shown, fields };
    if (!work) return store(schema);
    setWork({ ...work, schema, changed: true });
    close();
  };
  /** The fields with what the open form holds, or null when an input is still empty. */
  const withForm = (): FieldDefinition[] | null => {
    const label = missingLabel(form);
    setMissing(label);
    if (label) {
      formRef.current?.querySelector<HTMLElement>(`[aria-label="${label}"]`)?.focus();
      return null;
    }
    if (side === "edit" && field) return shown.fields.map((f) => (f === field ? applyForm(f, form) : f));
    const added = newField(shown, form);
    setFieldId(added.field_id);
    return [...shown.fields, added];
  };
  const submit = () => { const fields = withForm(); if (fields) void keep(fields); };
  const saveWork = () => {
    const fields = formChanged ? withForm() : shown.fields;
    if (fields) void store({ ...shown, fields });
  };
  const askDelete = () => {
    const why = field && deletionBlocked(field, shown.fields);
    if (why) setError(why); else close("delete");
  };

  if (part === "versions") {
    return (
      <SchemaVersions
        latest={latest} mayEdit={mayEdit} generated={row?.workspace === "R&D Lab"}
        onEdit={(from) => { startWork(from); void navigate(address); }}
        onBack={() => void navigate(address)}
        onStored={() => { setNote(null); void client.invalidateQueries({ queryKey: ["schema", schemaId] }); void client.invalidateQueries({ queryKey: ["schema-overview"] }); }}
      />
    );
  }

  const message = work ? workNote(latest, work) : side === "new" ? "The new field is added at the end of the list." : note;
  const addField = <button type="button" className="secondary" disabled={busy} onClick={() => leaveForm(() => openForm("new", EMPTY_FORM))}>Add field</button>;
  return (
    <div className="swb-split">
      <section className="swb-left" aria-label="Schema">
        <h2>{shown.name}</h2>
        <p className="swb-line">{headLine(latest, row)}</p>
        <div className="toolbar">
          {work ? (
            <>
              {addField}
              <button type="button" disabled={busy || !(work.changed || formChanged || work.from !== latest.version)} onClick={saveWork}>Save draft</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => (unsaved ? ask(dropWork) : dropWork())}>Cancel</button>
            </>
          ) : (
            <>
              {mayEdit && (latest.release_flag ? <button type="button" className="secondary" onClick={() => startWork(latest)}>Edit</button> : addField)}
              <button type="button" className="secondary" onClick={toOldPage}>Rules</button>
              {mayEdit && <button type="button" className="secondary" onClick={toOldPage}>Test</button>}
              {mayEdit && !latest.release_flag && <button type="button" onClick={toOldPage}>Release</button>}
              <button type="button" className="secondary" onClick={() => void navigate(`${address}/versions`)}>Versions and use</button>
            </>
          )}
        </div>
        <div className="swb-note">
          <p className="muted" data-covered={!!message || undefined} aria-hidden={!!message}>{shown.description}</p>
          <p role="status">{message}</p>
        </div>
        {error && !formOpen && <p className="error-text" role="alert">{error}</p>}
        <FieldTable fields={shown.fields} chosen={side === "new" ? undefined : field?.field_id} tags={tags} onChoose={choose} />
      </section>
      <section className="swb-right" aria-label="Field">
        {side === "delete" && field && (
          <>
            <h2>Delete this field?</h2>
            <p>{field.name}</p>
            <p className="muted">Released versions keep their fields.</p>
            <div className="toolbar">
              <button type="button" className="danger-outline" disabled={busy} onClick={() => void keep(shown.fields.filter((f) => f !== field))}>Delete field</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => close()}>Keep it</button>
            </div>
          </>
        )}
        {side === "read" && field && (
          <>
            {writable && <div className="toolbar"><button type="button" className="secondary" onClick={() => openForm("edit", formOf(field))}>Edit field</button></div>}
            <h2>{field.name}</h2>
            <FieldDetails field={field} />
          </>
        )}
        {formOpen && (
          <>
            <h2>{side === "new" ? "New field" : "Edit field"}</h2>
            <FieldEditor
              key={side === "new" ? "new" : field?.field_id} form={form} onForm={setForm} missing={missing} formRef={formRef} onSubmit={submit}
              preview={<PreviewHitsButton schemaId={schemaId} version={latest.version} keywords={form.seed_keywords} docTypes={form.doc_types} />}
            >
              {error && <p className="error-text" role="alert">{error}</p>}
              <div className="toolbar">
                <button type="submit" disabled={busy}>{side === "new" ? "Add field" : "Save"}</button>
                <button type="button" className="secondary" disabled={busy} onClick={() => leaveForm(() => close())}>Cancel</button>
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
