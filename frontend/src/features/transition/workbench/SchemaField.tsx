import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { openEntries } from "../../../lib/schemaTemplate";
import type { DataPointSchema, FieldDefinition } from "../../../types";
import { PreviewHitsButton } from "../../data_hub/definitions/PreviewHitsButton";
import { FieldDetails } from "./FieldDetails";
import { FieldEditor } from "./FieldEditor";
import { applyForm, formOf, sameForm, withField } from "./fieldForm";
import { FieldWindow } from "./FieldWindow";
import { useSchemaLeave } from "./place";
import { useLatest } from "./queries";
import { useFieldForm } from "./useFieldForm";
import { useMayEdit, useSchemaWork } from "./useSchemaWork";

interface Shown { schemaId: string; fieldId: string; edit?: boolean; onClose: () => void }

/** The window of one field for a page with a list of its own: read and changed as in the Schema Workbench. `edit` opens its form at once. */
export function SchemaField(shown: Shown) {
  const latest = useLatest(shown.schemaId).data;
  const field = latest?.fields.find((f) => f.field_id === shown.fieldId);
  return latest && field ? <LoadedField {...shown} latest={latest} field={field} /> : null;
}

function LoadedField({ latest, field, edit, onClose }: Shown & { latest: DataPointSchema; field: FieldDefinition }) {
  const mayEdit = useMayEdit(latest.schema_id);
  const { error, busy, setError, store } = useSchemaWork(latest);
  const [editing, setEditing] = useState(!!edit && mayEdit);
  const { form, put, missing, problem, check } = useFieldForm(formOf(field));
  const read = () => { setEditing(false); put(formOf(field)); setError(null); };
  const { ask, question } = useSchemaLeave(editing && !sameForm(form, formOf(field)), read);
  /** Runs `then`, after the question when the form holds input that is not saved. Not during a save: that ends the form itself. */
  const leave = (then: () => void) => {
    if (busy) return;
    if (editing && !sameForm(form, formOf(field))) ask(then); else then();
  };
  const submit = async () => {
    const { ok, blocked } = check(field, latest.fields);
    setError(blocked);
    if (ok && await store(withField(latest, field, form))) setEditing(false);
  };
  return (
    <>
      <FieldWindow title={field.name} editing={editing} place={null} onStep={() => {}} onClose={() => leave(onClose)}>
        {editing ? (
          <FieldEditor
            field={field} fields={latest.fields} item={null} gaps={openEntries(applyForm(field, form))}
            form={form} onForm={put} missing={missing} problem={problem} busy={busy} onSubmit={() => void submit()}
            preview={<PreviewHitsButton schemaId={latest.schema_id} version={latest.version ?? 1} keywords={form.seed_keywords} exclude={form.exclusion_keywords} docTypes={form.doc_types} />}
          >
            <div className="toolbar">
              {error && <p className="error-text" role="alert">{error}</p>}
              <button type="button" className="secondary" disabled={busy} onClick={() => leave(read)}>Cancel</button>
              <button type="submit" disabled={busy} aria-busy={busy}>Save</button>
            </div>
          </FieldEditor>
        ) : (
          <>
            <FieldDetails field={field} fields={latest.fields} item={null} />
            {mayEdit && <div className="toolbar"><button type="button" className="secondary" onClick={() => { put(formOf(field)); setEditing(true); }}><Icon name="Edit" />Edit field</button></div>}
          </>
        )}
      </FieldWindow>
      {question}
    </>
  );
}
