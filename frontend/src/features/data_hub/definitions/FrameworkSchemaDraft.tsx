import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../../../api/client";
import { Modal } from "../../../components/Modal";
import { apiMessage } from "../../../lib/apiError";
import { DocumentFields } from "./DocumentFields";
import { DraftProgress } from "./SchemaDrafts";
import { NO_DOCUMENT, draftHref } from "./schemaEdit";

/** The caller's newest draft that was started from this framework and is not saved yet. */
function useFrameworkDraft(frameworkId: string) {
  return useQuery({
    queryKey: ["schema-drafts"], queryFn: () => api.listSchemaDrafts(), retry: false,
    refetchInterval: (q) => (q.state.data?.drafts.some((d) => d.status === "running") ? 3000 : false),
    select: (list) => list.drafts.filter((d) => d.framework_id === frameworkId).sort((a, b) => b.created_at.localeCompare(a.created_at))[0],
  }).data;
}

function DraftDialog({ name, frameworkId, onClose }: { name: string; frameworkId: string; onClose: () => void }) {
  const client = useQueryClient();
  const [schemaName, setSchemaName] = useState(`${name} schema`);
  const [input, setInput] = useState(NO_DOCUMENT);
  const [started, setStarted] = useState<{ draftId: string; title: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => void client.invalidateQueries({ queryKey: ["schema-drafts"] });

  async function start(e: FormEvent) {
    e.preventDefault();
    if (!input.file || !schemaName.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const draft = await api.startSchemaDraft({ file: input.file, name: schemaName.trim(), kind: input.kind, focus: input.focus.trim() || undefined, framework_id: frameworkId });
      setStarted({ draftId: draft.draft_id, title: input.file.name.replace(/\.[^.]+$/, "") });
      refresh();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Draft from a document" onClose={onClose}>
      {started ? (
        <DraftProgress draftId={started.draftId} title={started.title} where="the link to review it appears under the button" onReady={() => { refresh(); onClose(); }} onClose={onClose} />
      ) : (
        <form className="defs-new" onSubmit={start}>
          <label className="field-label">
            Schema name
            <input value={schemaName} onChange={(e) => setSchemaName(e.target.value)} autoFocus />
          </label>
          <DocumentFields value={input} onChange={setInput} />
          {error && <p className="error-text" role="alert">{error}</p>}
          <div className="toolbar">
            <button type="submit" disabled={busy || !input.file || !schemaName.trim()}>Draft</button>
            <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          </div>
        </form>
      )}
    </Modal>
  );
}

/** Step 2 of a framework: `Draft from a document` (the draft remembers the framework), then `Drafting…` and, once ready,
 * `Review in Schema Workbench`, which comes back to `returnTo` with `schema=` and `draft=` after the save. */
export function FrameworkSchemaDraft({ frameworkId, name, returnTo }: { frameworkId: string; name: string; returnTo: string }) {
  const [open, setOpen] = useState(false);
  const draft = useFrameworkDraft(frameworkId);
  return (
    <div className="fw-draft">
      <button type="button" className="secondary" onClick={() => setOpen(true)}>Draft from a document</button>
      {draft?.status === "running" && <p className="muted" role="status">Drafting…</p>}
      {draft?.status === "done" && <p><a href={`${draftHref(draft.draft_id)}&return=${encodeURIComponent(returnTo)}`}>Review in Schema Workbench</a></p>}
      {draft?.status === "failed" && <p className="error-text">Drafting failed. {draft.message}</p>}
      {open && <DraftDialog name={name} frameworkId={frameworkId} onClose={() => setOpen(false)} />}
    </div>
  );
}
