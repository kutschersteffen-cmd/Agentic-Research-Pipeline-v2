import "./definitions.css";
import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { DocumentFields } from "./DocumentFields";
import { NO_DOCUMENT } from "./schemaEdit";

/** The form of a `Draft from a document` dialog: schema name, document, kind, focus. It starts the draft (remembering
 * `frameworkId` when given) and hands the new draft to `onStarted`; an error from there is shown in the form. */
export function SchemaDraftForm({ name, frameworkId, onStarted, onCancel }: {
  name: string;
  frameworkId?: string;
  onStarted: (draft: { draftId: string; title: string }) => void | Promise<void>;
  onCancel: () => void;
}) {
  const client = useQueryClient();
  const [schemaName, setSchemaName] = useState(`${name} schema`);
  const [input, setInput] = useState(NO_DOCUMENT);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start(e: FormEvent) {
    e.preventDefault();
    if (!input.file || !schemaName.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const draft = await api.startSchemaDraft({ file: input.file, name: schemaName.trim(), kind: input.kind, focus: input.focus.trim() || undefined, framework_id: frameworkId });
      await onStarted({ draftId: draft.draft_id, title: input.file.name.replace(/\.[^.]+$/, "") });
      void client.invalidateQueries({ queryKey: ["schema-drafts"] });
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="defs-new" onSubmit={start}>
      <label className="field-label">
        Schema name
        <input value={schemaName} onChange={(e) => setSchemaName(e.target.value)} autoFocus />
      </label>
      <DocumentFields value={input} onChange={setInput} />
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="toolbar">
        <button type="submit" disabled={busy || !input.file || !schemaName.trim()}>Draft</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
