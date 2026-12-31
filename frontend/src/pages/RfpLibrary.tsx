import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { ElapsedLine } from "../components/ElapsedLine";
import { announce } from "../lib/announce";
import { importingLine, importResultLine } from "../lib/progress";
import { useMe } from "../lib/reviewer";
import { errorDetail } from "../lib/themeLayers";
import type { RfpDocument, RfpLibraryEntry } from "../types";
import { DayField } from "../components/DayField";
import { Icon } from "../components/Icon";
import { apiMessage } from "../lib/apiError";

/** The Library tab of RFP answers: the answer library and the reference documents, which every draft is written from. */
export function RfpLibrary() {
  const me = useMe();
  const [library, setLibrary] = useState<RfpLibraryEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /** The number of files of a running library import; its result line stays until the next import starts. */
  const [importing, setImporting] = useState<number | null>(null);
  const [importResult, setImportResult] = useState<string | null>(null);
  const load = () => void api.listRfpLibrary().then(setLibrary, (e: Error) => setError(apiMessage(e)));
  useEffect(load, []);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setBusy(false);
      load();
    }
  }

  function importFiles(ev: React.FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const files = (new FormData(ev.currentTarget).getAll("files") as File[]).filter((f) => f.size > 0);
    setImportResult(null);
    setImporting(files.length);
    void act(async () => {
      try {
        const line = importResultLine(await api.importRfpLibrary(files));
        setImportResult(line);
        announce(line);
      } finally {
        setImporting(null);
      }
    });
  }

  const approver = me?.role === "approver";
  return (
    <div className="rfp-library">
      {error && <p className="error-text" role="alert">{error}</p>}

      <section>
        <h3>Answer library</h3>
        <p className="help-text">Past approved answers, searched first for every question.</p>
        {approver && (
          <div className="inline-fields">
            <form className="inline-fields" onSubmit={importFiles}>
              <input id="rfp-library-files" name="files" type="file" accept=".docx,.xlsx" multiple required aria-label="Past RFP responses" />
              <button disabled={busy} aria-busy={busy}>Import past responses</button>
            </form>
          </div>
        )}
        {importing !== null && <ElapsedLine text={(seconds) => importingLine(importing, seconds)} />}
        {importResult && <p className="muted" role="status">{importResult}</p>}
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Question</th><th>Answer</th><th>Source</th><th>Review by</th><th>Status</th><th /></tr></thead>
            <tbody>
              {library?.length === 0 && <tr><td colSpan={6} className="muted">The library is empty: import past RFP responses.</td></tr>}
              {library?.map((e) => (
                <tr key={e.id}>
                  <td>{e.question}</td>
                  <td>{e.answer}</td>
                  <td>{e.source}</td>
                  <td>{e.review_by}</td>
                  <td>{e.status}</td>
                  <td>
                    {approver && e.status === "active" && (
                      <button className="secondary" disabled={busy} aria-busy={busy} onClick={() => void act(() => api.retireRfpEntry(e.id))}>Retire</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <ReferenceDocuments approver={approver} />
    </div>
  );
}

/** Reference documents (spec §6): the table for everyone, the upload form and Retire for approvers. Its errors show
 * here, next to the form, not in the page's alert above the fold. */
function ReferenceDocuments({ approver }: { approver: boolean }) {
  const [documents, setDocuments] = useState<RfpDocument[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uploads, setUploads] = useState(0); // a new day field after an upload: the reset of the form does not reach it
  const heading = useRef<HTMLHeadingElement>(null);
  const running = useRef(false);
  // a failed reload never hides the error of the action before it
  const load = () => api.listRfpDocuments().then(setDocuments, (e) => setError((prev) => prev ?? errorDetail(e)));
  useEffect(() => void load(), []);

  async function act(fn: () => Promise<string>) {
    if (running.current) return; // a second click while busy does nothing
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      announce(await fn());
    } catch (e) {
      setError(errorDetail(e));
    } finally {
      running.current = false;
      setBusy(false);
      await load();
    }
  }

  function upload(ev: React.FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const formEl = ev.currentTarget;
    const form = new FormData(formEl);
    const title = String(form.get("title"));
    const replaces = String(form.get("replaces") ?? "");
    void act(async () => {
      await api.uploadRfpDocument(form.get("file") as File, title, String(form.get("document_date")),
        Number(form.get("priority")), replaces ? Number(replaces) : null);
      formEl.reset();
      setUploads((n) => n + 1);
      return `Uploaded ${title}`;
    });
  }

  function retire(d: RfpDocument) {
    // the button leaves with its row, so focus goes to the section heading rather than the page body
    void act(async () => {
      await api.retireRfpDocument(d.id);
      heading.current?.focus();
      return `Retired ${d.title}`;
    });
  }

  const active = documents?.filter((d) => d.status === "active") ?? [];
  return (
    <section className="rfp-documents">
      <h3 ref={heading} tabIndex={-1}>Reference documents</h3>
      <p className="help-text">
        Used only where the answer library does not answer a question, priority 1 first. PDF or Word, with a text layer.
      </p>
      {error && <p className="error-text" role="alert">{error}</p>}
      {approver && (
        <form className="inline-fields" onSubmit={upload}>
          <label className="field-label">File<input id="rfp-document-file" name="file" type="file" accept=".pdf,.docx" required /></label>
          <label className="field-label">Title<input id="rfp-document-title" name="title" required /></label>
          <label className="field-label">Document date<DayField key={uploads} id="rfp-document-date" name="document_date" required /></label>
          <label className="field-label">Priority (1 = first)<input id="rfp-document-priority" name="priority" type="number" min={1} step={1} defaultValue={1} required /></label>
          <label className="field-label">Replaces
            <select id="rfp-document-replaces" name="replaces" defaultValue="">
              <option value="">Nothing</option>
              {active.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
            </select>
          </label>
          {/* aria-disabled, not disabled: a focused button that becomes disabled drops focus to <body> */}
          <button aria-disabled={busy} aria-busy={busy}><Icon name="Upload" />Upload document</button>
        </form>
      )}
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Priority</th><th>Title</th><th>File</th><th>Document date</th><th>Review by</th><th>Status</th><th /></tr></thead>
          <tbody>
            {documents?.length === 0 && <tr><td colSpan={7} className="muted">No reference documents yet.</td></tr>}
            {documents?.map((d) => (
              <tr key={d.id}>
                <td>{d.priority}</td>
                <td>{d.title}</td>
                <td>{d.filename}</td>
                <td>{d.document_date}</td>
                <td>{d.review_by}</td>
                <td>{d.status}</td>
                <td>
                  {approver && d.status === "active" && (
                    <button className="secondary" aria-disabled={busy} aria-busy={busy} onClick={() => retire(d)}>Retire</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
