import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { apiMessage, isNotFound } from "../../../lib/apiError";
import type { SchemaDraft } from "../../../types";
import { returnAddress } from "../../data_hub/definitions/schemaEdit";
import { useSchemaDraft } from "../../data_hub/definitions/useSchemaDraft";
import { draftSteps, type StartWith } from "./schemaStart";
import { openDraft, stopDraft } from "./queries";
import { HOME, keepOrigin, MADE, schemaPath } from "./tables";
import { useKeepFocus } from "./useKeepFocus";

/** `#/transition/workbench/new?draft=<id>`: a draft while ARP writes it, when it is ready to open, and when it failed. */
export function DraftScreen({ draftId, mayEdit }: { draftId: string; mayEdit: boolean }) {
  const draft = useSchemaDraft(draftId);
  if (draft.isError) return <p className="error-text" role="alert">{isNotFound(draft.error) ? "This draft does not exist or has expired." : apiMessage(draft.error)}</p>;
  if (!draft.data) return <p className="muted" role="status">Loading…</p>;
  if (draft.data.status === "saved") return <p>This draft is saved as <a href={`#${schemaPath(draft.data.schema_id)}`}>{draft.data.name}</a>.</p>;
  return draft.data.status === "failed" ? <FailedDraft draft={draft.data} mayEdit={mayEdit} /> : <WrittenDraft draft={draft.data} mayEdit={mayEdit} />;
}

function WrittenDraft({ draft, mayEdit }: { draft: SchemaDraft; mayEdit: boolean }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const { search } = useLocation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = draft.status === "done";
  const pane = useKeepFocus(ready);

  async function act(what: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await what();
    } catch (err) {
      setError(apiMessage(err));
    }
    await Promise.all(["schema-draft", "schema-drafts", "schema-overview"].map((key) => client.invalidateQueries({ queryKey: [key] })));
    setBusy(false);
  }
  /** Saves the draft as v1 and goes to it, or back to the page the draft was started from. */
  const open = () => act(async () => {
    await openDraft(draft);
    const back = returnAddress(new URLSearchParams(search).get("return"), draft.schema_id, draft.draft_id);
    void navigate(back ?? keepOrigin(schemaPath(draft.schema_id), search), { state: MADE });
  });

  return (
    <div className="swb-split swb-split-wide">
      <section className="swb-left" aria-label="Draft" ref={pane} tabIndex={-1}>
        <h2>{draft.name}</h2>
        <p className="swb-line" role="status">{ready ? "The draft is ready." : "ARP is writing the draft. You can leave this page; the draft appears in the list."}</p>
        <div className="swb-steps">
          <table className="plain-table">
            <thead><tr><th scope="col">Step</th><th scope="col">State</th></tr></thead>
            <tbody>
              {draftSteps(draft).map(([name, state]) => (
                <tr key={name}><td>{name}</td><td data-tone={state === "Done" ? "done" : state === "Waiting" ? undefined : "working"}>{state}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        {error && <p className="error-text" role="alert">{error}</p>}
        {mayEdit && (
          <div className="toolbar">
            {ready
              ? <button type="button" disabled={busy} onClick={() => void open()}>Open the draft</button>
              : <button type="button" className="secondary" disabled={busy} onClick={() => void act(() => stopDraft(draft.draft_id))}>Stop</button>}
          </div>
        )}
      </section>
      <section className="swb-right"><h2>What happens next</h2><p className="muted">{ready ? "You read and change the fields before anything is used." : "When the draft is ready, you can open it here."}</p></section>
    </div>
  );
}

function FailedDraft({ draft, mayEdit }: { draft: SchemaDraft; mayEdit: boolean }) {
  const pane = useKeepFocus(true);
  const navigate = useNavigate();
  const { search } = useLocation();
  const again = (way: StartWith["way"]) => {
    const state: StartWith = { way, name: draft.name, text: draft.text ?? "", frameworkId: draft.framework_id };
    void navigate(keepOrigin(`${HOME}/new`, search), { state });
  };
  return (
    <div className="swb-split swb-split-wide">
      <section className="swb-left" aria-label="Draft" ref={pane} tabIndex={-1}>
        <h2>The draft could not be written</h2>
        <p className="swb-line">{draft.document ? draft.document.title + draft.document.suffix : "Your description"}</p>
        <p className="error-text" role="alert">{draft.message}</p>
        <p className="muted">Nothing was saved. Upload a version with selectable text, or describe what you want to know.</p>
        {mayEdit && (
          <div className="toolbar">
            <button type="button" onClick={() => again("upload")}>Upload another file</button>
            <button type="button" className="secondary" onClick={() => again("describe")}>Describe it instead</button>
          </div>
        )}
      </section>
      <section className="swb-right"><h2>What happens next</h2><p className="muted">Your earlier schemas are not affected.</p></section>
    </div>
  );
}
