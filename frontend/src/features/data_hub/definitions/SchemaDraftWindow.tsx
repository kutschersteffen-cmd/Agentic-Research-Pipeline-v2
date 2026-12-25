import "./definitions.css";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { api } from "../../../api/client";
import { Modal } from "../../../components/ui/Modal";
import { apiMessage } from "../../../lib/apiError";
import { DocumentFields } from "./DocumentFields";
import { NO_DOCUMENT } from "./schemaEdit";

/** The `Draft from the methodology document` window: schema name, document, kind, focus. It starts the draft
 * and hands the new draft to `onStarted`; an error from there is shown in the form. */
export function SchemaDraftWindow({ name, onStarted, onClose }: {
  name: string;
  onStarted: (draft: { draftId: string; title: string }) => void | Promise<void>;
  onClose: () => void;
}) {
  const client = useQueryClient();
  const form = useId();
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
      const draft = await api.startSchemaDraft({ file: input.file, name: schemaName.trim(), kind: input.kind, focus: input.focus.trim() || undefined });
      await onStarted({ draftId: draft.draft_id, title: input.file.name.replace(/\.[^.]+$/, "") });
      void client.invalidateQueries({ queryKey: ["schema-drafts"] });
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Draft from the methodology document" onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form={form} disabled={busy || !input.file || !schemaName.trim()} aria-busy={busy}>Draft</button>
      </>
    )}>
      <form id={form} className="defs-new" onSubmit={start}>
        <label className="field-label">
          Schema name
          <input value={schemaName} onChange={(e) => setSchemaName(e.target.value)} autoFocus />
        </label>
        <DocumentFields value={input} onChange={setInput} />
        {error && <p className="error-text" role="alert">{error}</p>}
      </form>
    </Modal>
  );
}
