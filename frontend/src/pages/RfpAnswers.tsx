import { Fragment, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, downloadFile } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { ElapsedLine } from "../components/ElapsedLine";
import { announce } from "../lib/announce";
import { activatable } from "../lib/activatable";
import { PanelShowContext, type PanelSelection } from "../lib/contextPanel";
import { scanDisclosureText } from "../lib/disclosureGuard";
import { importingLine, importResultLine } from "../lib/progress";
import { STATUS_BADGE } from "../lib/rfp";
import { errorDetail } from "../lib/themeLayers";
import { useMe } from "../lib/reviewer";
import type { RfpDocument, RfpLibraryEntry, RfpProject, RfpProjectSummary, RfpQuestion } from "../types";

const RUNNING = new Set(["detecting", "drafting"]);
const rank = { viewer: 0, analyst: 1, approver: 2 } as const;
/** What the tick box of each flag says. */
const FLAG_CHECKED: Record<string, string> = {
  "check figure": "Figures checked",
  "disclosure wording": "Disclosure wording checked",
  "similar question": "Similar question checked",
  "several answers": "Answer chosen between several",
};

interface Props {
  /** The RFP in the address (`&project=7`); null opens the newest one. */
  projectId: number | null;
  onOpen: (id: number | null) => void;
  /** Where the page puts its Answer and Library tabs. */
  onSelection: (selection: PanelSelection | null) => void;
}

/** RFP answers, a mode of Notes & reports (`#/agent?mode=rfp`): the questions of one RFP as a table with a status chip each. A
 * question opens in the panel's `Answer` tab; the `Library` tab holds the RFPs, the answer library and the reference documents. */
export function RfpAnswers({ projectId, onOpen, onSelection }: Props) {
  const publish = onSelection;
  const onOpenRef = useRef(onOpen);
  onOpenRef.current = onOpen;
  const open = useCallback((id: number | null) => onOpenRef.current(id), []);
  const [projects, setProjects] = useState<RfpProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // bumped when the library creates an RFP, so the list is read again
  useEffect(() => {
    if (projectId != null) return; // the list only picks the newest RFP when none is named
    api.listRfpProjects().then(setProjects, (e: Error) => setError(e.message));
  }, [version, projectId]);
  const id = projectId ?? (projects && projects.length > 0 ? Math.max(...projects.map((p) => p.id)) : null);
  const library = useMemo(() => <Library onOpen={open} onCreated={() => setVersion((v) => v + 1)} />, [open]);
  const [answer, setAnswer] = useState<{ node: ReactNode; title: string } | null>(null); // the open question, from ProjectView
  const selection = useMemo<PanelSelection>(
    () => ({ title: answer?.title ?? "RFP answers", tabs: { ...(answer ? { answer: answer.node } : {}), library } }),
    [answer, library],
  );
  useLayoutEffect(() => {
    publish(selection);
    return () => publish(null);
  }, [publish, selection]);
  const showPanel = useContext(PanelShowContext);

  if (id === null) {
    return (
      <div className="rfp-page">
        {error && <p className="error-text" role="alert">{error}</p>}
        {projects !== null && <p className="muted">No RFPs yet. Upload one in the Library.</p>}
        <div className="toolbar"><button type="button" className="secondary" onClick={() => showPanel("library")}>Library</button></div>
      </div>
    );
  }
  return <ProjectView key={id} id={id} onAnswer={setAnswer} onLibrary={() => showPanel("library")} />;
}

/** The Library tab: upload an RFP, the RFPs, the answer library and the reference documents. */
function Library({ onOpen, onCreated }: { onOpen: (id: number) => void; onCreated: () => void }) {
  const me = useMe();
  const [projects, setProjects] = useState<RfpProjectSummary[] | null>(null);
  const [library, setLibrary] = useState<RfpLibraryEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /** The number of files of a running library import; its result line stays until the next import starts. */
  const [importing, setImporting] = useState<number | null>(null);
  const [importResult, setImportResult] = useState<string | null>(null);
  const load = () => {
    api.listRfpProjects().then(setProjects, (e: Error) => setError(e.message));
    api.listRfpLibrary().then(setLibrary, (e: Error) => setError(e.message));
  };
  useEffect(load, []);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      load();
    }
  }

  function createProject(ev: React.FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = new FormData(ev.currentTarget);
    const file = form.get("file") as File;
    void act(async () => {
      const made = await api.createRfpProject(file, String(form.get("investor")), String(form.get("due_date") ?? ""));
      onCreated();
      onOpen(made.id);
    });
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
        <h3>RFPs</h3>
        {me && rank[me.role] >= rank.analyst && (
          <form className="inline-fields" onSubmit={createProject}>
            <input id="rfp-file" name="file" type="file" accept=".docx,.xlsx" required aria-label="Investor's RFP file" />
            <input id="rfp-investor" name="investor" required placeholder="Investor" aria-label="Investor" />
            <input id="rfp-due" name="due_date" type="date" aria-label="Due date" />
            <button disabled={busy}>Upload RFP</button>
          </form>
        )}
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Investor</th><th>File</th><th>Due</th><th>Status</th><th>Approved</th></tr></thead>
            <tbody>
              {projects?.length === 0 && <tr><td colSpan={5} className="muted">No RFPs yet.</td></tr>}
              {projects?.map((p) => (
                <tr key={p.id}>
                  <td><a href={`#/agent?mode=rfp&project=${p.id}`}>{p.investor}</a></td>
                  <td>{p.filename}</td>
                  <td>{p.due_date ?? "—"}</td>
                  <td>{p.run_status}</td>
                  <td>{p.approved_count} of {p.question_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h3>Answer library</h3>
        <p className="help-text">Past approved answers, searched first for every question.</p>
        {approver && (
          <div className="inline-fields">
            <form className="inline-fields" onSubmit={importFiles}>
              <input id="rfp-library-files" name="files" type="file" accept=".docx,.xlsx" multiple required aria-label="Past RFP responses" />
              <button disabled={busy}>Import past responses</button>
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
                      <button className="secondary" disabled={busy} onClick={() => void act(() => api.retireRfpEntry(e.id))}>Retire</button>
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
          <label className="field-label">Document date<input id="rfp-document-date" name="document_date" type="date" required /></label>
          <label className="field-label">Priority (1 = first)<input id="rfp-document-priority" name="priority" type="number" min={1} step={1} defaultValue={1} required /></label>
          <label className="field-label">Replaces
            <select id="rfp-document-replaces" name="replaces" defaultValue="">
              <option value="">Nothing</option>
              {active.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
            </select>
          </label>
          {/* aria-disabled, not disabled: a focused button that becomes disabled drops focus to <body> */}
          <button aria-disabled={busy}>Upload document</button>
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
                    <button className="secondary" aria-disabled={busy} onClick={() => retire(d)}>Retire</button>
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

function ProjectView({ id, onAnswer, onLibrary }: { id: number; onAnswer: (a: { node: ReactNode; title: string } | null) => void; onLibrary: () => void }) {
  const me = useMe();
  const showPanel = useContext(PanelShowContext);
  const [project, setProject] = useState<RfpProject | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mine, setMine] = useState(false);
  const [liveStewardship, setLiveStewardship] = useState(false);
  const [confirmExport, setConfirmExport] = useState(false);
  const [selected, setSelected] = useState<number | null>(null); // the question open in the panel's Answer tab
  const [ticked, setTicked] = useState<string | null>(null); // the answers with figures the approver has checked, as ids

  const running = project !== null && RUNNING.has(project.run_status);
  useEffect(() => {
    api.getRfpProject(id).then(setProject, (e: Error) => setError(e.message));
  }, [id]);
  // Bumped by every action, so a poll that started before it never overwrites its newer result.
  const actions = useRef(0);
  // Keyed on `running`, so a run started from this page ("Auto-fill again") is polled too.
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      const seen = actions.current;
      api.getRfpProject(id).then((p) => seen === actions.current && setProject(p), (e: Error) => setError(e.message));
    }, 2000); // answers are stored one by one while the run works
    return () => clearInterval(timer);
  }, [id, running]);

  const act = useCallback(async (fn: () => Promise<RfpProject>) => {
    setError(null);
    actions.current += 1;
    try {
      const result = await fn();
      actions.current += 1; // also drops a poll that started while this request was in flight
      setProject(result);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  // The open question is the panel's Answer tab.
  const open = project?.questions.find((q) => q.id === selected) ?? null;
  const answerNode = useMemo(() => open && <QuestionCard key={open.id} q={open} projectId={id} act={act} />, [open, id, act]);
  const location = open?.location;
  useLayoutEffect(() => {
    onAnswer(answerNode ? { node: answerNode, title: `Question ${location}` } : null);
    return () => onAnswer(null);
  }, [answerNode, location, onAnswer]);

  if (!project) return error ? <p className="error-text" role="alert">{error}</p> : <p className="muted">Loading…</p>;
  const unapproved = project.question_count - project.approved_count;
  const shown = mine ? project.questions.filter((q) => q.assignee === me?.user_id) : project.questions;
  // "Approve all unchanged" sends the questions the table shows, so an answer that arrived later is never approved unseen
  const unchanged = shown.filter((q) => q.unchanged);
  const figureIds = unchanged.filter((q) => q.flags.includes("check figure")).map((q) => q.id);
  const withFigures = figureIds.length;
  const figuresChecked = ticked === figureIds.join(","); // another answer with figures arriving clears the tick
  const approveUnchanged = () =>
    act(async () => {
      const done = unwrap(await typedApi.POST("/api/rfp/projects/{project_id}/approve-unchanged", {
        params: { path: { project_id: id } },
        body: { question_ids: unchanged.map((q) => q.id), confirm_figures: figuresChecked },
      }));
      setTicked(null);
      announce(`${done.approved} approved, ${done.skipped} skipped`);
      return done.project as RfpProject; // the typed client's optional fields read as the served type
    });
  const readTheRest = () =>
    act(async () => {
      const started = unwrap(await typedApi.POST("/api/rfp/projects/{project_id}/autofill", {
        params: { path: { project_id: id } },
        body: { include_live_stewardship: liveStewardship, only_not_checked: true },
      }));
      return started as RfpProject; // the typed client's optional fields read as the served type
    });
  const download = () => {
    setConfirmExport(false);
    downloadFile(api.rfpExportUrl(id), project.filename).catch((e: Error) => setError(e.message));
  };

  return (
    <div className="rfp-page">
      <p className="help-text">
        <strong>{project.investor}</strong> · {project.filename}{project.due_date ? ` · due ${project.due_date}` : ""} ·{" "}
        {project.answered_count} of {project.question_count} answered · {project.approved_count} approved · {project.not_located} not located · {project.run_status}
      </p>
      {error && <p className="error-text" role="alert">{error}</p>}
      {(project.not_checked ?? []).length > 0 && (
        <div className="toolbar rfp-not-read">
          <p className="help-text">
            {(project.not_checked ?? []).map((r) => `Part of the file was not read: ${r.first} to ${r.last}.`).join(" ")}
          </p>
          {me && rank[me.role] >= rank.analyst && !running && (
            <button className="secondary" onClick={() => void readTheRest()}>Read the rest</button>
          )}
        </div>
      )}
      <div className="toolbar">
        <label className="field-label checkbox-label">
          <input id="rfp-mine" type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Assigned to me
        </label>
        {me && rank[me.role] >= rank.analyst && (
          <>
            <label className="field-label checkbox-label">
              <input
                id="rfp-live-stewardship"
                type="checkbox"
                checked={liveStewardship}
                onChange={(e) => setLiveStewardship(e.target.checked)}
              />{" "}
              Live StewardIQ evidence (external-safe)
            </label>
            <button className="secondary" onClick={() => void act(() => api.autofillRfp(id, liveStewardship))}>
              Auto-fill again
            </button>
          </>
        )}
        <button onClick={() => (unapproved > 0 ? setConfirmExport(true) : download())}>Download filled file</button>
        <a href={`#/agent/refine/rfp/${id}`} className="button-link secondary">Refine in Agent</a>
        <button type="button" className="secondary" onClick={onLibrary}>Library</button>
      </div>
      {me?.role === "approver" && unchanged.length > 0 && (
        <div className="toolbar rfp-approve-unchanged">
          {withFigures > 0 && (
            <label className="field-label checkbox-label">
              <input id="rfp-figures-checked" type="checkbox" checked={figuresChecked} onChange={(e) => setTicked(e.target.checked ? figureIds.join(",") : null)} />{" "}
              {withFigures} of these {withFigures === 1 ? "answers contains" : "answers contain"} figures. I have checked them.
            </label>
          )}
          <button disabled={withFigures > 0 && !figuresChecked} onClick={() => void approveUnchanged()}>
            Approve {unchanged.length} unchanged {unchanged.length === 1 ? "answer" : "answers"}
          </button>
        </div>
      )}
      {confirmExport && (
        <div className="card" role="alertdialog" aria-label="Unapproved questions">
          <p>
            {unapproved} {unapproved === 1 ? "question is" : "questions are"} not approved. Only approved answers are written into
            the file; the rest stay empty.
          </p>
          <div className="toolbar">
            <button onClick={download}>Download anyway</button>
            <button className="secondary" onClick={() => setConfirmExport(false)}>Cancel</button>
          </div>
        </div>
      )}
      {shown.length === 0 ? (
        <p className="muted">{mine ? "No questions are assigned to you." : "No questions found yet."}</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table rfp-questions" aria-label="Questions">
            <thead><tr><th>#</th><th>Question</th><th>Draft</th><th>Assigned to</th></tr></thead>
            <tbody>
              {shown.map((q) => (
                <tr key={q.id} className="clickable-row" aria-current={selected === q.id ? "true" : undefined} {...activatable(() => { setSelected(q.id); showPanel("answer"); })}>
                  <td className="mono">{q.location}</td>
                  <td>{q.question}</td>
                  <td>
                    <span className={STATUS_BADGE[q.status] ?? "badge"}>{q.status}</span>
                    {q.flags.map((f) => <span key={f} className="chip chip-warn">{f}</span>)}
                  </td>
                  <td>{q.assignee ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function QuestionCard({ q, projectId, act }: { q: RfpQuestion; projectId: number; act: (fn: () => Promise<RfpProject>) => Promise<void> }) {
  const me = useMe();
  const [answer, setAnswer] = useState(q.answer);
  const [confirmed, setConfirmed] = useState<string[]>([]);
  useEffect(() => setAnswer(q.answer), [q.answer]);
  const canEdit = !!me && rank[me.role] >= rank.analyst;
  const canApprove = me?.role === "approver" && q.status !== "approved" && q.last_editor !== me.user_id && q.answer.trim() !== "";
  // Four-eyes: say so where the Approve button would be, instead of leaving it out silently.
  const ownEdit = me?.role === "approver" && q.status !== "approved" && q.last_editor === me.user_id;
  // The base entry's question is that of the source citing it; the comparison itself is worked out by the server.
  // `?? []`: the AC-145 stub in tests/e2e/test_showcase_stewardship_side.py sends no segments; keep this guard
  const segments = q.segments ?? [];
  const showChange = (q.status === "drafted" || q.status === "edited") && q.base_entry_id != null && segments.length > 0;
  const baseQuestion = q.sources.find((src) => src.entry_id === q.base_entry_id)?.entry_question;

  return (
    <section className="rfp-question" aria-label={`Question ${q.location}`}>
      <p className="muted">{q.location} → answer at {q.answer_location}</p>
      <h3>{q.question}</h3>
      <div className="chip-row">
        <span className={STATUS_BADGE[q.status] ?? "badge"}>{q.status}</span>
        {q.flags.map((f) => <span key={f} className="chip chip-warn">{f}</span>)}
        <span className="chip">{q.assignee ? `assigned to ${q.assignee}` : "unassigned"}</span>
        {q.last_editor && <span className="chip">last edited by {q.last_editor}</span>}
      </div>
      {q.status === "drafted" && q.document_priority === 0 && <p className="muted">From approved answers only</p>}
      {q.status === "drafted" && q.document_priority != null && q.document_priority > 0 && (
        <p className="muted">Uses documents (priority {q.document_priority})</p>
      )}
      {showChange && (
        <div>
          <p className="help-text">
            {segments.every((seg) => seg.change === "kept") ? "Approved answer, unchanged" : `${q.kept_share}% unchanged from the approved answer`}
            {baseQuestion && <> · based on <strong>{baseQuestion}</strong></>}
          </p>
          <p>
            {segments.map((seg, i) => (
              <Fragment key={i}>
                {i > 0 && " "}
                {/* screen readers do not announce <ins>/<del>, so each mark says what it is */}
                {seg.change === "added" ? (
                  <ins><span className="visually-hidden">added: </span>{seg.text}</ins>
                ) : seg.change === "removed" ? (
                  <del><span className="visually-hidden">removed: </span>{seg.text}</del>
                ) : (
                  seg.text
                )}
              </Fragment>
            ))}
          </p>
        </div>
      )}
      <label className="field-label">
        Answer
        <textarea id={`rfp-answer-${q.id}`} rows={3} value={answer} readOnly={!canEdit} onChange={(e) => setAnswer(e.target.value)} />
      </label>
      {(() => {
        const scan = scanDisclosureText(answer);
        if (scan.findings.length === 0) return null;
        return (
          <p className={scan.hasBlock ? "error-text" : "help-text"} role={scan.hasBlock ? "alert" : "status"}>
            <strong>{scan.hasBlock ? "Prohibited disclosure wording:" : "Disclosure wording review:"}</strong>{" "}
            {scan.findings.map((f) => `[${f.severity}] '${f.matchedText}' (${f.category}) — ${f.suggestion}`).join(" · ")}
          </p>
        );
      })()}
      {q.sources.length > 0 && (
        <ul>
          {q.sources.map((s, i) => (
            <li key={i}>
              {s.kind === "document" ? (
                <>
                  <span className="chip">document</span> <strong>{s.title}</strong>{s.page != null && <>, p. {s.page}</>} “{s.quote}”{" "}
                  <span className="muted">— {s.file}</span>
                </>
              ) : (
                <>
                  <span className="chip">approved answer</span> <strong>{s.entry_question}</strong> “{s.quote}”{" "}
                  <span className="muted">— {s.file ? `${s.file}, ${s.location}` : s.source}</span>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {canEdit && (
        <div className="toolbar">
          <button disabled={answer === q.answer} onClick={() => void act(() => api.editRfpAnswer(projectId, q.id, answer))}>Save answer</button>
          <button className="secondary" onClick={() => void act(() => api.assignRfp(projectId, q.id, q.assignee === me?.user_id ? null : me?.user_id ?? null))}>
            {q.assignee === me?.user_id ? "Unassign me" : "Assign to me"}
          </button>
          <button className="secondary" onClick={() => void act(() => api.leaveRfpBlank(projectId, q.id))}>Leave blank</button>
        </div>
      )}
      <div data-box="decision" className="rfp-decision">
        <p className="decision-title">Approve as second person</p>
        {q.status === "approved" && <p className="help-text">Approved: it is in the investor’s file and in the library.</p>}
        {canApprove && (
          <div className="inline-fields">
            {q.flags.map((f) => (
              <label key={f}>
                <input type="checkbox" checked={confirmed.includes(f)} onChange={(e) => setConfirmed(e.target.checked ? [...confirmed, f] : confirmed.filter((x) => x !== f))} />
                {FLAG_CHECKED[f] ?? "Stale source checked"}
              </label>
            ))}
            <button disabled={q.flags.some((f) => !confirmed.includes(f))} onClick={() => void act(() => api.approveRfp(projectId, q.id, confirmed))}>
              Approve
            </button>
          </div>
        )}
        {ownEdit && <p className="help-text">A second person is needed: you edited this answer last, and another approver must approve it.</p>}
        {q.status !== "approved" && !canApprove && !ownEdit && <p className="help-text">A second person approves every answer.</p>}
      </div>
    </section>
  );
}
