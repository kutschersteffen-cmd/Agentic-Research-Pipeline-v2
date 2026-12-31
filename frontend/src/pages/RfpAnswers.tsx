import { Fragment, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, downloadFile } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { EmptyCard } from "../components/EmptyCard";
import type { Refine } from "../components/RefineThread";
import { longDate, type Source, type Step, type StepMark } from "../features/agent/answer";
import { Fold } from "../features/agent/PlanRecord";
import { Mark, SourceList, StepList } from "../features/agent/StepList";
import { refineResultLines } from "../lib/agent";
import { announce } from "../lib/announce";
import { PANEL_DOCKED, PanelShowContext, type PanelSelection } from "../lib/contextPanel";
import { scanDisclosureText } from "../lib/disclosureGuard";
import { useMe } from "../lib/reviewer";
import { needsOther } from "../lib/reviewKeys";
import { RFP_RUNNING, shownRequest, withNumbers } from "../lib/rfp";
import { useFocusAfter } from "../lib/useFocusAfter";
import type { RfpProject, RfpProjectSummary, RfpQuestion } from "../types";
import { RfpLibrary } from "./RfpLibrary";
import { WorkButton } from "../components/WorkButton";
import { DayField } from "../components/DayField";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { apiMessage } from "../lib/apiError";
import { storing } from "../lib/storing";

const rank = { viewer: 0, analyst: 1, approver: 2 } as const;
/** What the tick box of each flag says. */
const FLAG_CHECKED: Record<string, string> = {
  "check figure": "Figures checked",
  "disclosure wording": "Disclosure wording checked",
  "similar question": "Similar question checked",
  "several answers": "Answer chosen between several",
  "simulated figures": "Simulated figures seen",
  "withdrawn case study": "Withdrawn case study: text checked",
};
/** The same for a person who does not approve. */
const FLAG_OPEN: Record<string, string> = {
  "check figure": "the figures", "disclosure wording": "the disclosure wording", "similar question": "that the similar question means the same",
  "several answers": "which of several approved answers fits", "simulated figures": "the simulated figures",
  "withdrawn case study": "the text, since the case study was withdrawn",
};
const settled = (q: RfpQuestion) => q.status === "approved" || q.status === "left blank";
/** Scrolls the list just far enough that `el` is in view: its top when it is taller than the list. The page itself never moves. */
function reveal(box: HTMLElement | null, el: HTMLElement | null) {
  if (!box || !el) return;
  const view = box.getBoundingClientRect();
  const { top, bottom } = el.getBoundingClientRect();
  if (top < view.top) box.scrollTop += top - view.top;
  else if (bottom > view.bottom) box.scrollTop += Math.min(bottom - view.bottom, top - view.top);
}
/** The next question below `from` that is shown and not settled; after the last one, the first. Null when none is left. */
function nextOpen(questions: RfpQuestion[], from: number, shown: (q: RfpQuestion) => boolean): number | null {
  const at = questions.findIndex((q) => q.id === from);
  return [...questions.slice(at + 1), ...questions.slice(0, at + 1)].find((q) => shown(q) && !settled(q))?.id ?? null;
}
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const WRONG_TYPE = "Only Excel (.xlsx) and Word (.docx) files can be read.";
const UNSAVED = "Save or discard your text first.";
const hasFiles = (e: DragEvent) => e.dataTransfer?.types?.includes("Files") ?? false;

type Panel = Pick<PanelSelection, "panes">["panes"];
interface Props {
  /** The RFP in the address (`&project=7`); null shows the list of all. */
  projectId: number | null;
  onOpen: (id: number | null) => void;
  /** Where the page puts its Steps, Sources and Library tabs. */
  onSelection: (selection: PanelSelection | null) => void;
  /** The changes asked for in the chat box. */
  refine?: Refine;
  /** The question on screen, which the chat box talks about. */
  onQuestion?: (id: number | null) => void;
  /** The question in the address (`&question=12`): it is the one open, when the RFP has it. */
  focusQuestion?: number | null;
}

/** RFP answers, a document page of Agent ARP (`#/agent?mode=rfp`): every RFP, or all questions of one below each other. The sources stand in the
 * side panel, next to the library the answers are written from. A questionnaire dropped anywhere on the page starts a new RFP. */
export function RfpAnswers({ projectId, onOpen, onSelection, refine, onQuestion, focusQuestion }: Props) {
  const me = useMe();
  const canEdit = !!me && rank[me.role] >= rank.analyst;
  const [panes, setPanes] = useState<Panel>(undefined); // of the open RFP, from ProjectView
  const [dropped, setDropped] = useState<File | null>(null); // a questionnaire waiting on the list for its investor
  const [dragging, setDragging] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const unsaved = useRef(false); // the open RFP holds text that was typed and not saved
  const library = useMemo(() => <RfpLibrary />, []);
  const selection = useMemo<PanelSelection>(() => ({
    title: "Steps and sources", tabs: { library },
    panes: panes ?? [{ id: "steps", label: "Steps", content: <div className="ag-pane"><p className="ag-lead">Pick an RFP to see its steps and sources here.</p></div> }],
  }), [panes, library]);
  useLayoutEffect(() => {
    onSelection(selection);
    return () => onSelection(null);
  }, [onSelection, selection]);

  useEffect(() => {
    if (!notice) return;
    const gone = window.setTimeout(() => setNotice(null), 6000); // its own effect: the drop listeners below are set again whenever `onOpen` changes
    return () => window.clearTimeout(gone);
  }, [notice]);
  useEffect(() => {
    const refuse = (text: string) => setNotice(text);
    const over = (e: DragEvent) => { if (hasFiles(e)) { e.preventDefault(); setDragging(canEdit); } };
    const leave = (e: DragEvent) => { if (e.relatedTarget === null) setDragging(false); };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e) || (e.target as Element | null)?.closest?.('input[type="file"]')) return;
      e.preventDefault(); // else the browser opens the file
      setDragging(false);
      const file = e.dataTransfer?.files?.[0];
      if (!canEdit || !file || (e.target as Element | null)?.closest?.(".ctx-panel")) return; // the panel has its own drop places (Library)
      if (unsaved.current) return refuse(UNSAVED);
      if (!/\.(xlsx|docx)$/i.test(file.name)) return refuse(WRONG_TYPE);
      setNotice(null);
      setDropped(file);
      if (projectId !== null) onOpen(null);
    };
    document.addEventListener("dragover", over);
    document.addEventListener("dragleave", leave);
    document.addEventListener("drop", drop);
    return () => {
      document.removeEventListener("dragover", over);
      document.removeEventListener("dragleave", leave);
      document.removeEventListener("drop", drop);
    };
  }, [canEdit, projectId, onOpen]);

  return (
    <div className="rfp-drop" data-dragging={dragging || undefined}>
      {dragging && <p className="rfp-drop-hint" role="status">Drop the questionnaire to start an RFP</p>}
      {notice && <p className="error-text" role="alert">{notice}</p>}
      {projectId === null ? <ProjectList onOpen={onOpen} dropped={dropped} onTaken={() => setDropped(null)} />
        : <ProjectView key={projectId} id={projectId} onPanes={setPanes} refine={refine} onQuestion={onQuestion} focusQuestion={focusQuestion} unsaved={unsaved} />}
    </div>
  );
}

const Status = ({ mark, children }: { mark: StepMark; children: ReactNode }) => <span className="ag-status"><Mark mark={mark} />{children}</span>;

function projectStatus(p: RfpProjectSummary): [StepMark, string] {
  if (RFP_RUNNING.has(p.run_status)) return ["run", "Drafting"];
  if (p.run_status === "failed") return ["flag", "Stopped"];
  return p.question_count > 0 && p.decided_count === p.question_count ? ["ok", p.approved_count === p.question_count ? "Approved" : "Done"] : ["wait", "In review"];
}

/** Every RFP, newest first, and the upload of a new questionnaire. */
function ProjectList({ onOpen, dropped, onTaken }: { onOpen: (id: number) => void; dropped: File | null; onTaken: () => void }) {
  const me = useMe();
  const [projects, setProjects] = useState<RfpProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unread, setUnread] = useState<Error | null>(null); // why the list could not be read
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (dropped) { setFile(dropped); onTaken(); }
  }, [dropped, onTaken]);
  const load = useCallback(() => api.listRfpProjects().then((all) => { setProjects([...all].sort((a, b) => b.id - a.id)); setUnread(null); }, setUnread), []);
  useEffect(() => void load(), [load]);

  async function upload(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = new FormData(ev.currentTarget);
    setBusy(true);
    setError(null);
    try {
      onOpen((await api.createRfpProject(file!, String(form.get("investor")), String(form.get("due_date") ?? ""))).id);
    } catch (e) {
      setError(apiMessage(e));
      setBusy(false);
    }
  }
  const discard = () => { setFile(null); input.current!.value = ""; };

  return (
    <>
      {me && rank[me.role] >= rank.analyst && (
        <form className="ag-drop" aria-label="New questionnaire" onSubmit={(ev) => void upload(ev)}>
          <input ref={input} type="file" accept=".docx,.xlsx" hidden aria-label="Investor's questionnaire" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          {file === null ? (
            <>
              <button type="button" className="ag-btn secondary" onClick={() => input.current?.click()}><Icon name="Upload" />Upload a questionnaire</button>
              <p>Excel or Word. ARP finds the questions and drafts the answers.</p>
            </>
          ) : (
            <>
              <p className="ag-drop-file">{file.name}</p>
              <label>Investor<input name="investor" required autoFocus autoComplete="off" /></label>
              <label>Due date (optional)<DayField name="due_date" /></label>
              <button type="button" className="secondary ag-btn" disabled={busy} onClick={discard}>Cancel</button>
              <button className="ag-btn" disabled={busy} aria-busy={busy}>Draft the answers</button>
            </>
          )}
        </form>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      {unread && <LoadError what="The questionnaires" error={unread} onRetry={load} />}
      {projects?.length === 0 && <EmptyCard title="No RFPs yet." text="A questionnaire you upload stands here with its open and approved answers." />}
      {projects !== null && projects.length > 0 && (
        <div className="ag-rows rfp-rows" tabIndex={0} role="region" aria-label="All RFPs">
          <table aria-label="RFPs">
            <thead><tr><th>Investor</th><th>Due</th><th className="ag-num ag-mid">Questions</th><th className="ag-num ag-wide">Approved</th><th>Status</th></tr></thead>
            <tbody>
              {projects.map((p) => {
                const [mark, text] = projectStatus(p);
                return (
                  <tr key={p.id}>
                    <td><a href={`#/agent?mode=rfp&project=${p.id}`}>{p.investor}</a></td>
                    <td className="ag-date">{p.due_date ? longDate(p.due_date) : "–"}</td>
                    <td className="ag-num ag-mid">{p.question_count}</td>
                    <td className="ag-num ag-wide">{p.approved_count}</td>
                    <td><Status mark={mark}>{text}</Status></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function ProjectView({ id, onPanes, refine, onQuestion, focusQuestion, unsaved }: {
  id: number; onPanes: (p: Panel) => void; refine?: Refine; onQuestion?: (id: number | null) => void; focusQuestion?: number | null; unsaved: { current: boolean };
}) {
  const me = useMe();
  const showPanel = useContext(PanelShowContext);
  const [project, setProject] = useState<RfpProject | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mine, setMine] = useState(false);
  const [filter, setFilter] = useState<"all" | "open">("all");
  const [picked, setPicked] = useState<number | null>(null);
  const [shown, setShown] = useState<{ qid: number; i: number } | null>(null); // the source in the panel; none: the first of the open question
  const [drafts, setDrafts] = useState<Record<number, { text: string; over: string }>>({}); // typed and not saved, per question, and the answer it was typed over
  const [ticked, setTicked] = useState<string | null>(null); // the answers with figures the approver has checked, as ids
  const canEdit = !!me && rank[me.role] >= rank.analyst;
  useEffect(() => {
    unsaved.current = Object.keys(drafts).length > 0;
    return () => { unsaved.current = false; };
  }, [drafts, unsaved]);

  const running = project !== null && RFP_RUNNING.has(project.run_status);
  // Bumped by every action, so a read that started before it never overwrites its newer result.
  const actions = useRef(0);
  const read = useCallback(() => {
    const seen = actions.current;
    return api.getRfpProject(id).then((p) => { if (seen === actions.current) setProject(p); }, (e: Error) => setError(apiMessage(e)));
  }, [id]);
  // Read at the start and again when a change from the chat box ends or is undone.
  const changes = refine?.turns?.map((t) => `${t.turn_id}${t.status}`).join() ?? "";
  useEffect(() => void read(), [read, changes]);
  // Keyed on `running`, so a run started from this page ("Draft again") is polled too.
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void read(), 2000); // answers are stored one by one while the run works
    return () => clearInterval(timer);
  }, [read, running]);

  const act = useCallback(async (fn: () => Promise<RfpProject>): Promise<RfpProject | null> => {
    setError(null);
    setBusy(true);
    actions.current += 1;
    try {
      const result = await fn();
      actions.current += 1; // also drops a poll that started while this request was in flight
      setProject(result);
      return result;
    } catch (e) {
      setError(apiMessage(e));
      return null;
    } finally {
      setBusy(false);
    }
  }, []);

  // The page opens on the question in the address, else on the first answer that waits for a person; from then on it stays on the question the person picks.
  const list = useRef<HTMLDivElement>(null);
  const first = project && !running ? (project.questions.find((q) => q.answer && !settled(q)) ?? project.questions.find((q) => !settled(q)))?.id ?? null : null;
  const started = useRef(false);
  const focused = useRef<number | null>(null);
  useEffect(() => {
    if (focusQuestion != null && focused.current !== focusQuestion && project?.questions.some((q) => q.id === focusQuestion)) {
      focused.current = focusQuestion;
      started.current = true;
      setPicked(focusQuestion);
    } else if (!started.current && first !== null) {
      started.current = true;
      setPicked((p) => p ?? first);
    }
  }, [first, focusQuestion, project]);
  const inView = (q: RfpQuestion) => (!mine || q.assignee === me?.user_id) && (filter === "all" || !settled(q)); // the questions the list shows
  const open = project?.questions.find((q) => q.id === picked && inView(q)) ?? null; // a question the list does not show is not open
  const openId = open?.id ?? null;
  const advanced = useRef(false); // an approval moved the open question: the keyboard follows it
  useEffect(() => {
    reveal(list.current, list.current?.querySelector<HTMLElement>("[data-open]") ?? null);
    if (advanced.current) {
      advanced.current = false;
      if (document.activeElement === document.body) document.getElementById(`rfp-answer-${openId}`)?.focus();
    }
  }, [openId]);
  useEffect(() => { onQuestion?.(openId); return () => onQuestion?.(null); }, [openId, onQuestion]);

  const at = shown && project?.questions.some((q) => q.id === shown.qid) ? shown : openId !== null ? { qid: openId, i: 0 } : null;
  const panes = useMemo<Panel>(() => project ? [
    { id: "steps", label: "Steps", content: (
      <div className="ag-pane">
        <StepList steps={projectSteps(project)} />
        {open && <QuestionRecord q={open} me={canEdit ? me!.user_id : null} busy={busy} onAssign={(to) => void act(() => api.assignRfp(id, open.id, to))} />}
        {canEdit && (
          <Fold title="Draft again">
            {() => (
              <>
                <p>Drafts every question that has no answer yet, for example after you added a document.</p>
                <WorkButton className="secondary ag-btn" onClick={() => act(() => api.autofillRfp(id))}>Draft open questions</WorkButton>
              </>
            )}
          </Fold>
        )}
      </div>
    ) },
    { id: "sources", label: "Sources", content: (() => {
      const q = project.questions.find((x) => x.id === at?.qid);
      return (
        <div className="ag-pane">
          {q && q.sources.length > 0 ? <SourceList sources={rfpSources(q)} picked={at!.i} onPick={(i) => setShown({ qid: q.id, i })} onOpen={() => undefined} />
            : <p className="ag-lead">{q ? "This answer has no source yet." : "Pick a question to see its sources here."}</p>}
          {q && <FigureRows source={q.sources[Math.min(at!.i, q.sources.length - 1)]} />}
        </div>
      );
    })() },
  ] : undefined, [project, open, me, canEdit, busy, act, id, at?.qid, at?.i]);
  useLayoutEffect(() => { onPanes(panes); }, [panes, onPanes]);
  useLayoutEffect(() => () => onPanes(undefined), [onPanes]);

  if (!project) return error ? <p className="error-text" role="alert">{error}</p> : <p className="ag-lead loading" role="status">Loading the questionnaire…</p>;

  const number = (q: RfpQuestion) => project.questions.indexOf(q) + 1;
  const shownQuestions = project.questions.filter(inView);
  // "Approve unchanged" sends the questions the list shows, so an answer that arrived later is never approved unseen
  const unchanged = shownQuestions.filter((q) => q.unchanged);
  const notRead = project.not_checked ?? [];
  const done = !running && project.questions.length > 0 && project.questions.every(settled);
  const approved = project.questions.filter((q) => q.status === "approved").length;
  const dropDraft = (qid: number) => setDrafts(({ [qid]: _, ...rest }) => rest);
  const openQuestion = (qid: number | null) => { setPicked(qid); setShown(null); };
  const pick = (q: RfpQuestion) => {
    openQuestion(q.id);
    if (q.sources.length > 0 && window.matchMedia(PANEL_DOCKED).matches) showPanel("sources");
  };
  /** After a decision the next open question below opens, after the last one the first. */
  const moveOn = (from: number) => (p: RfpProject | null) => {
    if (!p) return false;
    advanced.current = true;
    openQuestion(nextOpen(p.questions, from, inView));
    return true;
  };
  const status = (q: RfpQuestion): [StepMark, string] =>
    q.status === "approved" ? ["ok", "Approved"] : q.status === "left blank" ? ["ok", "Left blank"]
      : !q.answer.trim() ? (running ? ["idle", "Next"] : ["flag", q.status === "no source" && project.run_status !== "failed" ? "No source" : "No answer"])
      : me?.role === "approver" && !needsOther(me, [q.last_editor]) ? ["wait", "Your review"] : ["wait", "Second person"];
  const readTheRest = () => act(async () => unwrap(await typedApi.POST("/api/rfp/projects/{project_id}/autofill", {
    params: { path: { project_id: id } }, body: { include_live_stewardship: false, only_not_checked: true }, // the old field is ignored
  })) as RfpProject); // the typed client's optional fields read as the served type
  const excel = !project.filename.toLowerCase().endsWith(".docx");
  const empty = shownQuestions.length === 0;

  return (
    <article className="rfp-page">
      <div className="rfp-bar">
        <span className="rfp-file">{project.filename}</span>
        {project.due_date && <span className="rfp-due">Due {longDate(project.due_date)}</span>}
        <span className="rfp-count">
          <span className="rfp-track" aria-hidden="true">{project.questions.map((q) => <i key={q.id} data-settled={settled(q) || undefined} />)}</span>
          <b>{running ? `${project.answered_count ?? 0} of ${project.question_count} answered` : `${approved} of ${project.question_count} approved`}</b>
        </span>
        <span className="chips" role="group" aria-label="Filter">
          <button type="button" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>All</button>
          <button type="button" aria-pressed={filter === "open"} onClick={() => setFilter("open")}>Open</button>
        </span>
        <WorkButton className="secondary ag-btn" onClick={() => downloadFile(api.rfpExportUrl(id), project.filename).catch((e: Error) => setError(apiMessage(e)))}>
          <Icon name="Download" />Download {excel ? "Excel" : "Word"}
        </WorkButton>
      </div>
      {project.not_located > 0 && <p className="ag-lead">{plural(project.not_located, "question")} could not be placed in the file.</p>}
      {notRead.length > 0 && (
        <div className="ag-dec">
          <p>{notRead.map((r) => `Part of the file was not read: ${r.first} to ${r.last}.`).join(" ")}</p>
          {canEdit && !running && <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={() => void readTheRest()}>Read the rest</button>}
        </div>
      )}
      {project.questions.some((q) => q.assignee) && (
        <label className="checkbox-label ag-filter"><input id="rfp-mine" type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Assigned to me</label>
      )}
      {me?.role === "approver" && unchanged.length > 0 && (
        <ApproveUnchanged questions={unchanged} busy={busy} ticked={ticked} onTick={setTicked} onApprove={(confirm) => void act(async () => {
          const r = await storing(async () => unwrap(await typedApi.POST("/api/rfp/projects/{project_id}/approve-unchanged", {
            params: { path: { project_id: id } }, body: { question_ids: unchanged.map((q) => q.id), confirm_figures: confirm },
          })));
          setTicked(null);
          announce(`${r.approved} approved, ${r.skipped} skipped`);
          return r.project as RfpProject; // the typed client's optional fields read as the served type
        })} />
      )}
      {running && <p className="ag-work" role="status">{project.run_status === "detecting" ? "ARP is looking for the questions." : "ARP is drafting the answers. You can review the first ones now."}</p>}
      {project.run_status === "failed" && <p className="error-text">ARP stopped before every question was drafted. Start it again under Steps, Draft again.</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {refine && newest(refine) && <ChangeResult refine={refine} canEdit={canEdit} questions={project.questions} />}
      <div className="rfp-list" ref={list} tabIndex={0} role="region" aria-label="All questions">
        {done && (
          <>
            <h3>{project.question_count === 1 ? "The question is done" : `All ${project.question_count} questions are done`}</h3>
            <p className="ag-lead">The file keeps the layout of the questionnaire you uploaded.</p>
          </>
        )}
        {empty && !done && <p className="ag-lead">{mine ? "No questions are assigned to you." : filter === "open" && project.questions.length > 0 ? "No question is open." : running ? "ARP is reading the questionnaire." : "No questions found yet."}</p>}
        {shownQuestions.map((q) => {
          const [mark, text] = status(q);
          const isOpen = q.id === openId;
          return (
            <section key={q.id} className="rfp-q" aria-label={`Question ${q.location}`} data-open={isOpen || undefined} aria-current={isOpen ? "true" : undefined}>
              <span className="mono rfp-n">Q{number(q)}</span>
              <button type="button" id={`rfp-q-${q.id}`} className="rfp-t" aria-expanded={isOpen} onClick={() => pick(q)}>{q.question}</button>
              <Status mark={mark}>{text}</Status>
              <div className="rfp-b">
                {isOpen ? (
                  <QuestionView q={q} busy={busy} text={settled(q) ? q.answer : drafts[q.id]?.text ?? q.answer} run={project.run_status}
                    newer={drafts[q.id] !== undefined && drafts[q.id].over !== q.answer}
                    onText={(t) => t === q.answer ? dropDraft(q.id) : setDrafts((d) => ({ ...d, [q.id]: { text: t, over: d[q.id]?.over ?? q.answer } }))}
                    onSave={() => void act(() => api.editRfpAnswer(id, q.id, drafts[q.id].text)).then((p) => p && dropDraft(q.id))}
                    onReopen={() => void act(() => api.editRfpAnswer(id, q.id, q.answer))}
                    onBlank={() => void act(() => api.leaveRfpBlank(id, q.id)).then((p) => { if (moveOn(q.id)(p)) dropDraft(q.id); })}
                    onApprove={(flags) => void act(() => api.approveRfp(id, q.id, flags)).then(moveOn(q.id))} onLibrary={() => showPanel("library")} />
                ) : (
                  <p className="rfp-a">{settled(q) && !q.answer.trim() ? "The field stays empty in the investor’s file." : q.answer.trim() ? q.answer : emptyNote(project.run_status)}</p>
                )}
                {q.sources.length > 0 && (
                  <div className="chips">
                    {q.sources.map((s, i) => (
                      <button key={i} type="button" aria-pressed={at?.qid === q.id && at.i === i}
                        onClick={() => { setShown({ qid: q.id, i }); showPanel("sources"); }}>{chip(q, s)}</button>
                    ))}
                  </div>
                )}
              </div>
            </section>
          );
        })}
      </div>
    </article>
  );
}

const newest = (refine: Refine) => refine.turns?.at(-1);

/** What the last change asked for in the chat box did, with its undo. */
function ChangeResult({ refine, canEdit, questions }: { refine: Refine; canEdit: boolean; questions: RfpQuestion[] }) {
  const turn = newest(refine)!;
  return (
    <div className="ag-change">
      <p className="ag-q">{shownRequest(turn.message, questions)}</p>
      {turn.status === "running" ? <p className="ag-work" role="status">ARP is changing the answers. {turn.total > 0 && `${turn.done} of ${turn.total}`}</p>
        : turn.status === "failed" ? <p className="error-text">{turn.error || "The change failed."}</p>
        : turn.status === "undone" ? <p className="ag-lead">You undid this change.</p>
        : <p>{withNumbers(turn.reply ?? "", questions)}</p>}
      {(turn.status === "done" || turn.status === "failed") && refineResultLines("rfp", turn).map((l, i) => <p key={i} className="ag-lead">{withNumbers(l, questions)}</p>)}
      {turn.status === "done" && canEdit && turn.changed.length > 0 && (
        <button type="button" className="secondary ag-btn" disabled={refine.undoing || refine.running !== null} aria-busy={refine.undoing || refine.running !== null} onClick={() => void refine.undo()}><Icon name="Undo" />Undo this change</button>
      )}
      {refine.undoError && <p className="error-text" role="alert">{refine.undoError}</p>}
    </div>
  );
}

const emptyNote = (run: string) => RFP_RUNNING.has(run) ? "ARP has not drafted this answer yet." : run === "failed" ? "ARP stopped before it had an answer to this question."
  : "The approved answers and the documents do not cover the whole question, so ARP left it blank.";

type RfpSource = RfpQuestion["sources"][number];
/** `Engagements 286 of 400`; of an earlier year `Engagements 2025 240`. */
function figureChip(s: RfpSource): string {
  return [s.label, s.year !== new Date().getFullYear() && s.year, s.value, s.of && `of ${s.of}`].filter(Boolean).join(" ");
}
const FIGURE_LINK: Record<string, [string, string]> = { votes: ["Open the votes", "#/proxybeacon/analytics"], escalations: ["", ""], commitments: ["", ""] };
/** The rows of a figure, and a link to the page it comes from; nothing for another kind of source. */
function FigureRows({ source: s }: { source?: RfpSource }) {
  if (s?.kind === "case_study") {
    return <a href={`#/stewardiq/reports/case-studies/${encodeURIComponent(s.company_id ?? "")}/${encodeURIComponent(s.issue_id ?? "")}`}>Open the case study</a>;
  }
  if (s?.kind !== "figure") return null;
  const [text, href] = FIGURE_LINK[s.figure ?? ""] ?? ["Open the figures", "#/stewardiq/reports"];
  return (
    <>
      <p className="ag-lead">StewardIQ, as of {longDate(s.as_of ?? "")}</p>
      {(s.rows ?? []).length > 0 && (
        <table className="rfp-figure"><tbody>{s.rows!.map((r) => <tr key={r.label}><th scope="row">{r.label}</th><td>{r.value}</td></tr>)}</tbody></table>
      )}
      {text && <a href={href}>{text}</a>}
    </>
  );
}

/** The label of a source chip. */
function chip(q: RfpQuestion, s: RfpSource): string {
  if (s.kind === "figure") return figureChip(s);
  if (s.kind === "case_study") return s.withdrawn ? "Case study withdrawn" : `Case study ${s.title ?? ""}`.trim();
  if (s.kind === "document") return `Document ${s.title ?? s.file ?? ""}`.trim();
  if (q.base_entry_id == null || s.entry_id !== q.base_entry_id) return "Approved answer";
  const same = q.segments?.length ? q.segments.every((x) => x.change === "kept") : q.kept_share === 100;
  return same ? "Approved answer Unchanged" : q.kept_share != null ? `Approved answer ${q.kept_share}% unchanged` : "Approved answer";
}

/** One decision for every answer that is a word-for-word copy of an approved one. */
function ApproveUnchanged({ questions, busy, ticked, onTick, onApprove }: {
  questions: RfpQuestion[]; busy: boolean; ticked: string | null; onTick: (ids: string | null) => void; onApprove: (confirmFigures: boolean) => void;
}) {
  const figures = questions.filter((q) => q.flags.includes("check figure")).map((q) => q.id);
  const checked = ticked === figures.join(","); // another answer with figures arriving clears the tick
  return (
    <div className="ag-dec">
      <p>
        <b>{questions.length === 1 ? "One answer is" : `${questions.length} answers are`} the same as an approved one.</b>
        {figures.length > 0 && (
          <label className="checkbox-label">
            <input id="rfp-figures-checked" type="checkbox" checked={checked} onChange={(e) => onTick(e.target.checked ? figures.join(",") : null)} />{" "}
            {figures.length} of these {figures.length === 1 ? "answers contains" : "answers contain"} figures. I have checked them.
          </label>
        )}
      </p>
      <button type="button" className="secondary ag-btn" disabled={busy || (figures.length > 0 && !checked)} aria-busy={busy} onClick={() => onApprove(checked)}>
        <Icon name="Approve" />
        Approve {questions.length} unchanged {questions.length === 1 ? "answer" : "answers"}
      </button>
    </div>
  );
}

/** The open question: its answer, edited in place, and the decision about it. */
function QuestionView({ q, busy, text, newer, run, onText, onSave, onReopen, onBlank, onApprove, onLibrary }: {
  q: RfpQuestion; busy: boolean; text: string; newer: boolean; run: string; onText: (t: string) => void; onSave: () => void; onReopen: () => void;
  onBlank: () => void; onApprove: (confirmedFlags: string[]) => void; onLibrary: () => void;
}) {
  const me = useMe();
  const [confirmed, setConfirmed] = useState<string[]>([]);
  useFocusAfter(busy, `rfp-q-${q.id}`);
  const canEdit = !!me && rank[me.role] >= rank.analyst;
  const over = settled(q);
  const live = q.sources.some((s) => s.kind === "figure" || s.kind === "case_study" || (s.kind === "document" && s.document_id == null)); // figures of one day and case studies: the approved answer is no library entry
  const dirty = text !== q.answer;
  const empty = q.answer.trim() === "";
  const ownEdit = me?.role === "approver" && needsOther(me, [q.last_editor]);
  const canApprove = me?.role === "approver" && !ownEdit;
  // `?? []`: the AC-145 stub in tests/e2e/test_showcase_stewardship_side.py sends no segments; keep this guard
  const segments = q.segments ?? [];
  const compared = !over && q.base_entry_id != null && segments.length > 0;
  const same = segments.every((s) => s.change === "kept");
  const baseQuestion = q.sources.find((s) => s.entry_id === q.base_entry_id)?.entry_question;
  const scan = scanDisclosureText(text);
  const blank = <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={onBlank}>Leave blank</button>;

  return (
    <div className="ag-answer">
      {over ? <p className="rfp-a">{q.answer.trim() ? q.answer : "The field stays empty in the investor’s file."}</p> : (
        <>
          {empty && !dirty && <p className="rfp-a">{emptyNote(run)}</p>}
          <textarea id={`rfp-answer-${q.id}`} aria-label="Answer" rows={2} value={text} readOnly={!canEdit || busy} placeholder="Write the answer" onChange={(e) => onText(e.target.value)} />
        </>
      )}
      {compared && (
        <>
          <p className="ag-lead">
            {same ? "Approved answer, unchanged" : `${q.kept_share}% unchanged from the approved answer`}
            {baseQuestion && <>: “{baseQuestion}”</>}
          </p>
          {!same && (
            <Fold title="Compare with the approved answer">
              {() => (
                <p>
                  {segments.map((s, i) => (
                    <Fragment key={i}>
                      {i > 0 && " "}
                      {/* screen readers do not announce <ins>/<del>, so each mark says what it is */}
                      {s.change === "added" ? <ins><span className="visually-hidden">added: </span>{s.text}</ins>
                        : s.change === "removed" ? <del><span className="visually-hidden">removed: </span>{s.text}</del> : s.text}
                    </Fragment>
                  ))}
                </p>
              )}
            </Fold>
          )}
        </>
      )}
      {scan.findings.length > 0 && (
        <p className={scan.hasBlock ? "error-text" : "ag-disclosure"} role={scan.hasBlock ? "alert" : "status"}>
          <strong>{scan.hasBlock ? "Prohibited disclosure wording:" : "Disclosure wording review:"}</strong>{" "}
          {scan.findings.map((f) => `“${f.matchedText}” (${f.category}): ${f.suggestion}`).join(" ")}
        </p>
      )}
      {over ? (
        <div className="ag-next">
          {canEdit && <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={onReopen}>Reopen</button>}
          <p className="ag-lead">{q.status === "approved" ? `It is in the investor’s file${live ? "" : " and in the library"}.` : "The field stays empty in the investor’s file."}</p>
        </div>
      ) : dirty ? (
        <div className="ag-next">
          {newer && <p className="ag-newer" role="status">The answer changed while you typed. “Discard” shows the new one, “Save answer” replaces it.</p>}
          <button type="button" className="secondary ag-btn" disabled={busy} onClick={() => onText(q.answer)}>Discard</button>
          <button type="button" className="ag-btn" disabled={busy || !text.trim()} aria-busy={busy} onClick={onSave}><Icon name="Save" />Save answer</button>
        </div>
      ) : empty ? canEdit && (
        <div className="ag-next">
          <button type="button" className="secondary ag-btn" onClick={onLibrary}><Icon name="Add" />Add a document</button>
          {blank}
          <button type="button" className="ag-btn" disabled><Icon name="Save" />Save answer</button>
        </div>
      ) : (
        <div className="rfp-decision">
          <p>
            <b>{canApprove ? "Approve this answer?" : "This answer waits for a second person."}</b><br />
            {canApprove ? `It then goes into the investor’s file${live ? "" : " and into the library"}.`
              : ownEdit ? "A second person is needed: you edited this answer last, and another approver must approve it."
              : "A second person approves every answer."}
            {!canApprove && q.flags.length > 0 && <><br />To check first: {q.flags.map((f) => FLAG_OPEN[f] ?? "the stale source").join(", ")}.</>}
            {canApprove && q.flags.map((f) => (
              <label key={f} className="checkbox-label">
                <input type="checkbox" checked={confirmed.includes(f)} onChange={(e) => setConfirmed(e.target.checked ? [...confirmed, f] : confirmed.filter((x) => x !== f))} />{" "}
                {FLAG_CHECKED[f] ?? "Stale source checked"}
              </label>
            ))}
          </p>
          {canEdit && blank}
          {canApprove && <button type="button" className="ag-btn" disabled={busy || q.flags.some((f) => !confirmed.includes(f))} aria-busy={busy} onClick={() => onApprove(confirmed)}><Icon name="Approve" />Approve</button>}
        </div>
      )}
    </div>
  );
}

function projectSteps(p: RfpProject): Step[] {
  const found: Step = { mark: "ok", text: `Found ${plural(p.question_count, "question")}` };
  const answers = `${p.answered_count ?? 0} of ${p.question_count}`;
  if (p.run_status === "detecting") return [{ mark: "run", text: "Read the questionnaire" }, { mark: "idle", text: "Draft the answers" }, { mark: "idle", text: "Your review" }];
  if (p.run_status === "drafting") return [found, { mark: "run", text: "Draft the answers", detail: answers }, { mark: "idle", text: "Your review" }];
  const left = p.questions.filter((q) => !settled(q)).length;
  return [
    found,
    { mark: p.run_status === "failed" ? "flag" : "ok", text: "Drafted the answers", detail: answers },
    left === 0 && p.question_count > 0 ? { mark: "ok", text: "Every answer is reviewed" } : { mark: "wait", text: "Your review", detail: `${left} left` },
  ];
}

/** Where the picked answer comes from and who works on it, for the Steps pane. */
function QuestionRecord({ q, me, busy, onAssign }: { q: RfpQuestion; me: string | null; busy: boolean; onAssign: (to: string | null) => void }) {
  return (
    <>
      <h3>This answer</h3>
      {q.status === "drafted" && q.document_priority === 0 && !q.sources.some((s) => s.kind === "figure" || s.kind === "case_study") && <p>From approved answers only</p>}
      {q.status === "drafted" && q.document_priority != null && q.document_priority > 0 && <p>Uses documents (priority {q.document_priority})</p>}
      <p>Goes to {q.answer_location}</p>
      {q.last_editor && <p>Last edited by {q.last_editor}</p>}
      <p>{q.assignee ? `Assigned to ${q.assignee}` : "Not assigned"}</p>
      {me !== null && (
        <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={() => onAssign(q.assignee === me ? null : me)}>{q.assignee === me ? "Unassign me" : "Assign to me"}</button>
      )}
    </>
  );
}

const rfpSources = (q: RfpQuestion): Source[] => q.sources.map((s, i) => s.kind === "figure"
  ? { key: `${i}`, title: figureChip(s), detail: `StewardIQ, as of ${longDate(s.as_of ?? "")}` }
  : s.kind === "case_study"
  ? { key: `${i}`, title: s.title ?? "Case study", detail: `Released on ${longDate(s.released_at ?? "")}`, quote: s.quote }
  : s.kind === "document"
  ? { key: `${i}`, title: s.title ?? s.file ?? "Document", detail: ["Document", s.page != null && `p. ${s.page}`].filter(Boolean).join(", "), quote: s.quote }
  : { key: `${i}`, title: s.entry_question ?? "Approved answer", detail: `Approved answer, ${s.file ? `${s.file} ${s.location ?? ""}`.trim() : s.source ?? "library"}`, quote: s.quote });
