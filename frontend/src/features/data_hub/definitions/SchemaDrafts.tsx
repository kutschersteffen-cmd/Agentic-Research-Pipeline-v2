import { useEffect } from "react";
import { api } from "../../../api/client";
import { apiMessage, isNotFound } from "../../../lib/apiError";
import type { DataPointSchema, SchemaDraftRow } from "../../../types";
import { SchemaWorkbench } from "./SchemaWorkbench";
import { draftHref, reportLine } from "./schemaEdit";
import { useSchemaDraft } from "./useSchemaDraft";

const rowText = (d: SchemaDraftRow) =>
  d.status === "running" ? `${d.name}, drafting` : d.status === "done" ? `${d.name}, ready to review` : `${d.name}, failed${d.message ? `: ${d.message}` : ""}`;

const SHOWN = 10;

/** `Drafts`: the caller's schemas drafted from a document that are still drafting, ready to review or failed; the newest ten. */
export function DraftsSection({ drafts: all, selected }: { drafts: SchemaDraftRow[]; selected: string | null }) {
  if (!all.length) return null;
  const drafts = [...all].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, SHOWN);
  return (
    <section className="defs-drafts" aria-label="Drafts">
      <h2>Drafts</h2>
      <ul>
        {drafts.map((d) => (
          <li key={d.draft_id}>
            {d.status === "done"
              ? <a href={draftHref(d.draft_id)} aria-current={d.draft_id === selected ? "page" : undefined}>{rowText(d)}</a>
              : <span className={d.status === "failed" ? "error-text" : "muted"}>{rowText(d)}</span>}
          </li>
        ))}
      </ul>
      {all.length > SHOWN && <p className="muted">and {all.length - SHOWN} more</p>}
    </section>
  );
}

/** The dialog while a draft is drafting: what it is reading, then the way on once it is ready or has failed. */
export function DraftProgress({ draftId, title, where = "the draft appears under Drafts", onReady, onClose }: { draftId: string; title: string; where?: string; onReady: (draftId: string) => void; onClose: () => void }) {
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

/** `#/definitions/extraction?draft=<id>`: a draft that is ready opens in the workbench, unregistered; saving registers v1 and
 * `onSaved` then marks the draft saved. Any other state says where the draft is. */
export function DraftPane({ draftId, onSaved }: { draftId: string; onSaved: (saved: DataPointSchema) => void }) {
  const draft = useSchemaDraft(draftId);
  const data = draft.data;
  if (draft.isError) return <p className="error-text" role="alert">{isNotFound(draft.error) ? "This draft does not exist or has expired." : apiMessage(draft.error)}</p>;
  if (!data) return <p className="muted" role="status">Loading…</p>;
  if (data.status === "running") return <p className="muted" role="status">Drafting {data.name}…</p>;
  if (data.status === "failed") return <p className="error-text" role="alert">Drafting {data.name} failed. {data.message}</p>;
  if (data.status === "saved" || !data.schema) {
    return <p className="muted">This draft is saved as <a href={`#/definitions/extraction/${encodeURIComponent(data.schema_id)}`}>{data.schema_id}</a>.</p>;
  }
  return (
    <SchemaWorkbench
      key={draftId}
      schemaId={data.schema_id}
      unsaved={data.schema}
      sourceFile={{ url: api.schemaDraftDocumentUrl(draftId), title: data.document?.title ?? "" }}
      note={data.report && <p className="defs-draft-report" role="status">{reportLine(data.report)}</p>}
      onChange={onSaved}
    />
  );
}
