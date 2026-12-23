import { useEffect } from "react";
import { apiMessage } from "../../../lib/apiError";
import { useSchemaDraft } from "./useSchemaDraft";

/** The dialog while a draft is drafting: what it is reading, then the way on once it is ready or has failed. */
export function DraftProgress({ draftId, title, where, onReady, onClose }: { draftId: string; title: string; where: string; onReady: (draftId: string) => void; onClose: () => void }) {
  const draft = useSchemaDraft(draftId);
  const data = draft.data;
  useEffect(() => { if (data?.status === "done") onReady(draftId); }, [data?.status, draftId, onReady]);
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
              <p className="muted">You can close this; drafting goes on and {where}.</p>
            </>
          )}
      <div className="toolbar"><button type="button" className="secondary" onClick={onClose}>Close</button></div>
    </div>
  );
}
