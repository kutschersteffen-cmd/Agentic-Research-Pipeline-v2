import { useState } from "react";
import type { components } from "../../../../api/schema.gen";
import { Modal } from "../../../../components/Modal";
import { apiMessage } from "../../../../lib/apiError";
import { SchemaDraftForm } from "../SchemaDraftForm";
import { draftHref } from "../schemaEdit";
import { useSchemaDraft } from "../useSchemaDraft";
import { setDraft } from "./api";
import { benchmarkHref } from "./format";

type View = components["schemas"]["BenchmarkView"];

function DraftDialog({ bm, onStarted, onClose }: { bm: View; onStarted: (v: View) => void; onClose: () => void }) {
  async function link({ draftId }: { draftId: string }) {
    try {
      onStarted(await setDraft(bm.benchmark_id, draftId));
    } catch (err) {
      throw new Error(`The draft was started but not linked to this benchmark: ${apiMessage(err)}`);
    }
    onClose();
  }
  return (
    <Modal title="Draft from the methodology document" onClose={onClose}>
      <SchemaDraftForm name={bm.name} onStarted={link} onCancel={onClose} />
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
