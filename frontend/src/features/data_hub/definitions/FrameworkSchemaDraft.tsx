import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Modal } from "../../../components/Modal";
import { apiMessage } from "../../../lib/apiError";
import { newSchemaHref } from "../../../lib/schemaAddress";
import { SchemaDraftForm } from "./SchemaDraftForm";
import { schemaDraftsQuery, useSchemaDraft } from "./useSchemaDraft";

/** The caller's newest draft that was started from this framework and is not saved yet. */
function useFrameworkDraft(frameworkId: string) {
  return useQuery({
    ...schemaDraftsQuery,
    select: (list) => list.drafts.filter((d) => d.framework_id === frameworkId).sort((a, b) => b.created_at.localeCompare(a.created_at))[0],
  }).data;
}

/** The dialog while a draft is drafting: what it is reading, until it is ready or has failed. */
function DraftProgress({ draftId, title, onClose }: { draftId: string; title: string; onClose: () => void }) {
  const draft = useSchemaDraft(draftId);
  const data = draft.data;
  useEffect(() => { if (data?.status === "done") onClose(); }, [data?.status, onClose]);
  const reading = data?.document?.title ?? title;
  return (
    <div className="defs-new">
      {draft.isError
        ? <p className="error-text" role="alert">{apiMessage(draft.error)}</p>
        : data?.status === "failed"
          ? <p className="error-text" role="alert">Drafting failed. {data.message}</p>
          : (
            <>
              <p role="status">{data?.progress ? `Reading ${reading}: ${data.progress.windows_done} of ${data.progress.windows_total} parts` : `Reading ${reading}…`}</p>
              <p className="muted">You can close this; drafting goes on and the link to review it appears under the button.</p>
            </>
          )}
      <div className="toolbar"><button type="button" className="secondary" onClick={onClose}>Close</button></div>
    </div>
  );
}

function DraftDialog({ name, frameworkId, onClose }: { name: string; frameworkId: string; onClose: () => void }) {
  const [started, setStarted] = useState<{ draftId: string; title: string } | null>(null);
  return (
    <Modal title="Draft from a document" onClose={onClose}>
      {started ? (
        <DraftProgress draftId={started.draftId} title={started.title} onClose={onClose} />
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
