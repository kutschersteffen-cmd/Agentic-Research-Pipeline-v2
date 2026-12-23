import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Modal } from "../../../components/Modal";
import { newSchemaHref } from "../../../lib/schemaAddress";
import { DraftProgress } from "./SchemaDrafts";
import { SchemaDraftForm } from "./SchemaDraftForm";
import { schemaDraftsQuery } from "./useSchemaDraft";

/** The caller's newest draft that was started from this framework and is not saved yet. */
function useFrameworkDraft(frameworkId: string) {
  return useQuery({
    ...schemaDraftsQuery,
    select: (list) => list.drafts.filter((d) => d.framework_id === frameworkId).sort((a, b) => b.created_at.localeCompare(a.created_at))[0],
  }).data;
}

function DraftDialog({ name, frameworkId, onClose }: { name: string; frameworkId: string; onClose: () => void }) {
  const [started, setStarted] = useState<{ draftId: string; title: string } | null>(null);
  return (
    <Modal title="Draft from a document" onClose={onClose}>
      {started ? (
        <DraftProgress draftId={started.draftId} title={started.title} where="the link to review it appears under the button" onReady={onClose} onClose={onClose} />
      ) : (
        <SchemaDraftForm name={name} frameworkId={frameworkId} onStarted={setStarted} onCancel={onClose} />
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
      {draft?.status === "done" && <p><a href={newSchemaHref({ draft: draft.draft_id, return: returnTo })}>Review in Schema Workbench</a></p>}
      {draft?.status === "failed" && <p className="error-text">Drafting failed. {draft.message}</p>}
      {open && <DraftDialog name={name} frameworkId={frameworkId} onClose={() => setOpen(false)} />}
    </div>
  );
}
