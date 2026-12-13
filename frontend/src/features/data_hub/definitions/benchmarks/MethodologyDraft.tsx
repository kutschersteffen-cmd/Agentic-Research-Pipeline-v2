import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../../../../api/client";
import type { components } from "../../../../api/schema.gen";
import { Modal } from "../../../../components/Modal";
import { apiMessage } from "../../../../lib/apiError";
import { DocumentFields } from "../DocumentFields";
import { NO_DOCUMENT, draftHref } from "../schemaEdit";
import { useSchemaDraft } from "../useSchemaDraft";
import { setDraft } from "./api";
import { benchmarkHref } from "./format";
import { Labeled } from "./Labeled";

type View = components["schemas"]["BenchmarkView"];

function DraftDialog({ bm, onStarted, onClose }: { bm: View; onStarted: (v: View) => void; onClose: () => void }) {
  const client = useQueryClient();
  const [name, setName] = useState(`${bm.name} schema`);
  const [input, setInput] = useState(NO_DOCUMENT);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start(e: FormEvent) {
    e.preventDefault();
    if (!input.file || !name.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const draft = await api.startSchemaDraft({ file: input.file, name: name.trim(), kind: input.kind, focus: input.focus.trim() || undefined });
      onStarted(await setDraft(bm.benchmark_id, draft.draft_id));
      void client.invalidateQueries({ queryKey: ["schema-drafts"] });
      onClose();
    } catch (err) {
      setError(apiMessage(err));
      setBusy(false);
    }
  }

  return (
    <Modal title="Draft from the methodology document" onClose={onClose}>
      <form className="defs-new" onSubmit={start}>
        <Labeled label="Schema name">
          {(id) => <input id={id} value={name} onChange={(e) => setName(e.target.value)} autoFocus />}
        </Labeled>
        <DocumentFields value={input} onChange={setInput} />
        {error && <p className="error-text" role="alert">{error}</p>}
        <div className="toolbar">
          <button type="submit" disabled={busy || !input.file || !name.trim()}>Draft</button>
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  );
}

/** Under the Schema select: `Draft from the methodology document`, then `Drafting…` and, once ready, the link to review the
 * draft in the Schema Workbench, which comes back here with `schema=` and `draft=` after the save. */
export function MethodologyDraft({ bm, canEdit, onChange }: { bm: View; canEdit: boolean; onChange: (v: View) => void }) {
  const [open, setOpen] = useState(false);
  const draft = useSchemaDraft(bm.draft_id ?? null).data;
  const back = encodeURIComponent(benchmarkHref(bm.benchmark_id, 2));
  return (
    <div className="defs-bench-draft">
      {canEdit && <button type="button" className="secondary" onClick={() => setOpen(true)}>Draft from the methodology document</button>}
      {draft?.status === "running" && <p className="muted" role="status">Drafting…</p>}
      {draft?.status === "done" && <p><a href={`${draftHref(draft.draft_id)}&return=${back}`}>Review in Schema Workbench</a></p>}
      {draft?.status === "failed" && <p className="error-text" role="alert">Drafting failed: {draft.message}</p>}
      {open && <DraftDialog bm={bm} onStarted={onChange} onClose={() => setOpen(false)} />}
    </div>
  );
}
