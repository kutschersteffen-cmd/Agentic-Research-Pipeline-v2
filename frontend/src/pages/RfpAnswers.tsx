import { Fragment, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode, type Ref } from "react";
import { api, downloadFile } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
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

const rank = { viewer: 0, analyst: 1, approver: 2 } as const;
/** What the tick box of each flag says. */
const FLAG_CHECKED: Record<string, string> = {
  "check figure": "Figures checked",
  "disclosure wording": "Disclosure wording checked",
  "similar question": "Similar question checked",
  "several answers": "Answer chosen between several",
};
/** The same for a person who does not approve. */
const FLAG_OPEN: Record<string, string> = {
  "check figure": "the figures", "disclosure wording": "the disclosure wording", "similar question": "that the similar question means the same",
  "several answers": "which of several approved answers fits",
};
const settled = (q: RfpQuestion) => q.status === "approved" || q.status === "left blank";
/** Scrolls as little as it takes, and not at all while the first `enough` pixels (or the whole) are in view. */
function bringIntoView(el: HTMLElement | null, enough = Infinity) {
  const view = el?.closest(".ag-conv")?.getBoundingClientRect();
  if (!el || !view) return;
  const { top, height } = el.getBoundingClientRect();
  if (top < view.top || top + Math.min(height, enough) > view.bottom) el.scrollIntoView({ block: "nearest" });
}
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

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
}

/** RFP answers, a document page of Agent ARP (`#/agent?mode=rfp`): every RFP, or the questions of one with the picked answer below them. The
 * steps and sources stand in the side panel, next to the library the answers are written from. */
export function RfpAnswers({ projectId, onOpen, onSelection, refine, onQuestion }: Props) {
  const [panes, setPanes] = useState<Panel>(undefined); // of the open RFP, from ProjectView
  const library = useMemo(() => <RfpLibrary />, []);
  const selection = useMemo<PanelSelection>(() => ({
    title: "Steps and sources", tabs: { library },
    panes: panes ?? [{ id: "steps", label: "Steps", content: <div className="ag-pane"><p className="ag-lead">Pick an RFP to see its steps and sources here.</p></div> }],
  }), [panes, library]);
  useLayoutEffect(() => {
    onSelection(selection);
    return () => onSelection(null);
  }, [onSelection, selection]);
  return projectId === null ? <ProjectList onOpen={onOpen} /> : <ProjectView key={projectId} id={projectId} onPanes={setPanes} refine={refine} onQuestion={onQuestion} />;
}

const Status = ({ mark, children }: { mark: StepMark; children: ReactNode }) => <span className="ag-status"><Mark mark={mark} />{children}</span>;

function projectStatus(p: RfpProjectSummary): [StepMark, string] {
  if (RFP_RUNNING.has(p.run_status)) return ["run", "Drafting"];
  if (p.run_status === "failed") return ["flag", "Stopped"];
  return p.question_count > 0 && p.decided_count === p.question_count ? ["ok", p.approved_count === p.question_count ? "Approved" : "Done"] : ["wait", "In review"];
}

/** Every RFP, newest first, and the upload of a new questionnaire. */
function ProjectList({ onOpen }: { onOpen: (id: number) => void }) {
  const me = useMe();
  const [projects, setProjects] = useState<RfpProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    api.listRfpProjects().then((all) => setProjects([...all].sort((a, b) => b.id - a.id)), (e: Error) => setError(e.message));
  }, []);

  async function upload(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = new FormData(ev.currentTarget);
    setBusy(true);
    setError(null);
    try {
      onOpen((await api.createRfpProject(file!, String(form.get("investor")), String(form.get("due_date") ?? ""))).id);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  const drop = () => { setFile(null); input.current!.value = ""; };

  return (
    <>
      {me && rank[me.role] >= rank.analyst && (
        <form className="ag-drop" data-box="card" aria-label="New questionnaire" onSubmit={(ev) => void upload(ev)}>
          <input ref={input} type="file" accept=".docx,.xlsx" hidden aria-label="Investor's questionnaire" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          {file === null ? (
            <>
              <button type="button" className="ag-btn" onClick={() => input.current?.click()}>Upload a questionnaire</button>
              <p>Excel or Word. ARP finds the questions and drafts the answers.</p>
            </>
          ) : (
            <>
              <p className="ag-drop-file">{file.name}</p>
              <label>Investor<input name="investor" required autoFocus autoComplete="off" /></label>
              <label>Due date (optional)<input name="due_date" type="date" /></label>
              <button type="button" className="secondary ag-btn" disabled={busy} onClick={drop}>Cancel</button>
              <button className="ag-btn" disabled={busy} aria-busy={busy}>Draft the answers</button>
            </>
          )}
        </form>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      {projects?.length === 0 && <p className="ag-lead">No RFPs yet.</p>}
      {projects !== null && projects.length > 0 && (
        <div className="ag-rows" tabIndex={0} role="region" aria-label="All RFPs">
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

function ProjectView({ id, onPanes, refine, onQuestion }: { id: number; onPanes: (p: Panel) => void; refine?: Refine; onQuestion?: (id: number | null) => void }) {
  const me = useMe();
  const showPanel = useContext(PanelShowContext);
  const [project, setProject] = useState<RfpProject | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mine, setMine] = useState(false);
  const [liveStewardship, setLiveStewardship] = useState(false);
  const [picked, setPicked] = useState<number | null>(null);
  const [source, setSource] = useState(0);
  const [drafts, setDrafts] = useState<Record<number, { text: string; over: string }>>({}); // typed and not saved, per question, and the answer it was typed over
  const [ticked, setTicked] = useState<string | null>(null); // the answers with figures the approver has checked, as ids
  const canEdit = !!me && rank[me.role] >= rank.analyst;

  const running = project !== null && RFP_RUNNING.has(project.run_status);
  // Bumped by every action, so a read that started before it never overwrites its newer result.
  const actions = useRef(0);
  const read = useCallback(() => {
    const seen = actions.current;
    return api.getRfpProject(id).then((p) => { if (seen === actions.current) setProject(p); }, (e: Error) => setError(e.message));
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

  const act = useCallback(async (fn: () => Promise<RfpProject>): Promise<boolean> => {
    setError(null);
    setBusy(true);
    actions.current += 1;
    try {
      const result = await fn();
      actions.current += 1; // also drops a poll that started while this request was in flight
      setProject(result);
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }, []);

  // The page opens on the first answer that waits for a person; from then on it stays on the question the person picks.
  const frame = useRef<HTMLDivElement>(null);
  const first = project && !running ? (project.questions.find((q) => q.answer && !settled(q)) ?? project.questions.find((q) => !settled(q)))?.id ?? null : null;
  const started = useRef(false);
  useEffect(() => {
    if (started.current || first === null) return;
    started.current = true;
    setPicked((p) => p ?? first);
  }, [first]);
  useEffect(() => {
    const row = frame.current?.querySelector<HTMLElement>('[aria-current="true"]');
    const box = frame.current;
    if (row && box && (row.offsetTop < box.scrollTop + 32 || row.offsetTop + row.offsetHeight > box.scrollTop + box.clientHeight)) box.scrollTop = row.offsetTop - 32;
  }, [picked]);
  const open = project?.questions.find((q) => q.id === picked) ?? null;
  const openId = open?.id ?? null;
  // A picked question's answer and the result of a change come into view when they stand below it; what is in view stays where it is.
  const [showAnswer, setShowAnswer] = useState(0);
  const answer = useRef<HTMLElement>(null);
  const change = useRef<HTMLDivElement>(null);
  useEffect(() => { if (showAnswer > 0) bringIntoView(answer.current, 120); }, [showAnswer]);
  const newest = refine?.turns?.at(-1);
  const state = refine?.turns ? `${newest?.turn_id ?? ""}${newest?.status ?? ""}` : null;
  const seen = useRef(state);
  const bring = useRef<RfpProject | null>(null); // the RFP as it was when the change's state changed
  useEffect(() => {
    if (seen.current !== state) {
      if (seen.current !== null) bring.current = project; // null: the change was there when the page opened
      seen.current = state;
    }
    if (bring.current === null) return;
    bringIntoView(change.current);
    if (bring.current !== project) bring.current = null; // once more after the changed answer was read: it can push the result down
  }, [state, project]);
  useEffect(() => { onQuestion?.(openId); return () => onQuestion?.(null); }, [openId, onQuestion]);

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
                <label className="checkbox-label">
                  <input id="rfp-live-stewardship" type="checkbox" checked={liveStewardship} onChange={(e) => setLiveStewardship(e.target.checked)} />{" "}
                  Live StewardIQ evidence (external-safe)
                </label>
                <WorkButton className="secondary ag-btn" onClick={() => act(() => api.autofillRfp(id, liveStewardship))}>Draft open questions</WorkButton>
              </>
            )}
          </Fold>
        )}
        <Fold title="File">
          {() => (
            <>
              <p>{project.filename}</p>
              <p>Only approved answers are written into the file; the rest stay empty.</p>
              <WorkButton className="secondary ag-btn" onClick={() => downloadFile(api.rfpExportUrl(id), project.filename).catch((e: Error) => setError(e.message))}>Download the file as it is</WorkButton>
            </>
          )}
        </Fold>
      </div>
    ) },
    { id: "sources", label: "Sources", content: (
      <div className="ag-pane">
        {open && open.sources.length > 0 ? <SourceList sources={rfpSources(open)} picked={source} onPick={setSource} onOpen={() => undefined} />
          : <p className="ag-lead">{open ? "This answer has no source yet." : "Pick a question to see its sources here."}</p>}
      </div>
    ) },
  ] : undefined, [project, open, me, canEdit, busy, act, id, liveStewardship, source]);
  useLayoutEffect(() => { onPanes(panes); }, [panes, onPanes]);
  useLayoutEffect(() => () => onPanes(undefined), [onPanes]);

  if (!project) return error ? <p className="error-text" role="alert">{error}</p> : <p className="ag-lead loading" role="status">Loading the questionnaire…</p>;

  const number = (q: RfpQuestion) => project.questions.indexOf(q) + 1;
  const shown = mine ? project.questions.filter((q) => q.assignee === me?.user_id) : project.questions;
  // "Approve unchanged" sends the questions the table shows, so an answer that arrived later is never approved unseen
  const unchanged = shown.filter((q) => q.unchanged);
  const notRead = project.not_checked ?? [];
  const done = !running && project.questions.length > 0 && project.questions.every(settled);
  const dropDraft = (qid: number) => setDrafts(({ [qid]: _, ...rest }) => rest);
  const pick = (q: RfpQuestion) => {
    bring.current = null;
    setPicked(q.id);
    setShowAnswer((n) => n + 1);
    setSource(0);
    if (q.sources.length > 0 && window.matchMedia(PANEL_DOCKED).matches) showPanel("sources");
  };
  const status = (q: RfpQuestion): [StepMark, string] =>
    q.status === "approved" ? ["ok", "Approved"] : q.status === "left blank" ? ["ok", "Left blank"]
      : !q.answer.trim() ? (running ? ["idle", "Next"] : ["flag", q.status === "no source" && project.run_status !== "failed" ? "No source" : "No answer"])
      : me?.role === "approver" && !needsOther(me, [q.last_editor]) ? ["wait", "Your review"] : ["wait", "Second person"];
  const readTheRest = () => act(async () => unwrap(await typedApi.POST("/api/rfp/projects/{project_id}/autofill", {
    params: { path: { project_id: id } }, body: { include_live_stewardship: liveStewardship, only_not_checked: true },
  })) as RfpProject); // the typed client's optional fields read as the served type

  return (
    <article className="ag-turn">
      <p className="ag-lead">
        {project.filename}{project.due_date ? `, due ${longDate(project.due_date)}` : ""}. {project.answered_count ?? 0} of {project.question_count} answered, {project.approved_count} approved.
        {project.not_located > 0 && ` ${plural(project.not_located, "question")} could not be placed in the file.`}
      </p>
      {notRead.length > 0 && (
        <div className="ag-dec">
          <p>{notRead.map((r) => `Part of the file was not read: ${r.first} to ${r.last}.`).join(" ")}</p>
          {canEdit && !running && <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={() => void readTheRest()}>Read the rest</button>}
        </div>
      )}
      {project.questions.some((q) => q.assignee) && (
        <label className="checkbox-label ag-filter"><input id="rfp-mine" type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Assigned to me</label>
      )}
      {shown.length === 0 ? <p className="ag-lead">{mine ? "No questions are assigned to you." : running ? "ARP is reading the questionnaire." : "No questions found yet."}</p> : (
        <div className="ag-rows ag-picker" ref={frame} tabIndex={0} role="region" aria-label="All questions">
          <table aria-label="Questions">
            <thead><tr><th>No.</th><th>Question</th><th>Status</th></tr></thead>
            <tbody>
              {shown.map((q) => {
                const [mark, text] = status(q);
                return (
                  <tr key={q.id} aria-current={q.id === openId ? "true" : undefined}>
                    <td className="mono">Q{number(q)}</td>
                    <td><button type="button" id={`rfp-q-${q.id}`} onClick={() => pick(q)}>{q.question}</button></td>
                    <td><Status mark={mark}>{text}</Status></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {running && <p className="ag-work" role="status">{project.run_status === "detecting" ? "ARP is looking for the questions." : "ARP is drafting the answers. You can review the first ones now."}</p>}
      {project.run_status === "failed" && <p className="error-text">ARP stopped before every question was drafted. Start it again under Steps, Draft again.</p>}
      {me?.role === "approver" && unchanged.length > 0 && (
        <ApproveUnchanged questions={unchanged} busy={busy} ticked={ticked} onTick={setTicked} onApprove={(confirm) => void act(async () => {
          const r = unwrap(await typedApi.POST("/api/rfp/projects/{project_id}/approve-unchanged", {
            params: { path: { project_id: id } }, body: { question_ids: unchanged.map((q) => q.id), confirm_figures: confirm },
          }));
          setTicked(null);
          announce(`${r.approved} approved, ${r.skipped} skipped`);
          return r.project as RfpProject; // the typed client's optional fields read as the served type
        })} />
      )}
      {done && (
        <>
          <h3>{project.question_count === 1 ? "The question is done" : `All ${project.question_count} questions are done`}</h3>
          <p>The file keeps the layout of the questionnaire you uploaded.</p>
          <div className="ag-next">
            <WorkButton className="ag-btn" onClick={() => downloadFile(api.rfpExportUrl(id), project.filename).catch((e: Error) => setError(e.message))}>
              Download {project.filename.toLowerCase().endsWith(".docx") ? "Word" : "Excel"}
            </WorkButton>
          </div>
        </>
      )}
      {open && (
        <QuestionView ref={answer} key={open.id} q={open} number={number(open)} busy={busy} text={settled(open) ? open.answer : drafts[open.id]?.text ?? open.answer} run={project.run_status}
          newer={drafts[open.id] !== undefined && drafts[open.id].over !== open.answer}
          onText={(t) => t === open.answer ? dropDraft(open.id) : setDrafts((d) => ({ ...d, [open.id]: { text: t, over: d[open.id]?.over ?? open.answer } }))}
          onSave={() => void act(() => api.editRfpAnswer(id, open.id, drafts[open.id].text)).then((ok) => ok && dropDraft(open.id))}
          onReopen={() => void act(() => api.editRfpAnswer(id, open.id, open.answer))}
          onBlank={() => void act(() => api.leaveRfpBlank(id, open.id)).then((ok) => ok && dropDraft(open.id))}
          onApprove={(flags) => void act(() => api.approveRfp(id, open.id, flags))} onLibrary={() => showPanel("library")} />
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      {refine && newest && (
        <div className="ag-change" ref={change}>
          <p className="ag-q">{shownRequest(newest.message, project.questions)}</p>
          {newest.status === "running" ? <p className="ag-work" role="status">ARP is changing the answers. {newest.total > 0 && `${newest.done} of ${newest.total}`}</p>
            : newest.status === "failed" ? <p className="error-text">{newest.error || "The change failed."}</p>
            : newest.status === "undone" ? <p className="ag-lead">You undid this change.</p>
            : <p>{withNumbers(newest.reply ?? "", project.questions)}</p>}
          {(newest.status === "done" || newest.status === "failed") && refineResultLines("rfp", newest).map((l, i) => <p key={i} className="ag-lead">{withNumbers(l, project.questions)}</p>)}
          {newest.status === "done" && canEdit && newest.changed.length > 0 && (
            <button type="button" className="secondary ag-btn" disabled={refine.undoing || refine.running !== null} aria-busy={refine.undoing || refine.running !== null} onClick={() => void refine.undo()}>Undo this change</button>
          )}
          {refine.undoError && <p className="error-text" role="alert">{refine.undoError}</p>}
        </div>
      )}
    </article>
  );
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
        Approve {questions.length} unchanged {questions.length === 1 ? "answer" : "answers"}
      </button>
    </div>
  );
}

/** The picked question: its answer, edited in place, and the decision about it. */
function QuestionView({ ref, q, number, busy, text, newer, run, onText, onSave, onReopen, onBlank, onApprove, onLibrary }: {
  ref: Ref<HTMLElement>; q: RfpQuestion; number: number; busy: boolean; text: string; newer: boolean; run: string; onText: (t: string) => void; onSave: () => void; onReopen: () => void;
  onBlank: () => void; onApprove: (confirmedFlags: string[]) => void; onLibrary: () => void;
}) {
  const me = useMe();
  const [confirmed, setConfirmed] = useState<string[]>([]);
  useFocusAfter(busy, `rfp-q-${q.id}`);
  const canEdit = !!me && rank[me.role] >= rank.analyst;
  const over = settled(q);
  const live = q.sources.some((s) => s.kind === "document" && s.document_id == null); // figures of one day: the approved answer is no library entry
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
  const state = over ? (q.status === "approved" ? "approved answer" : "left blank") : empty ? "no draft" : "draft answer";
  const blank = <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={onBlank}>Leave blank</button>;

  return (
    <section ref={ref} className="ag-answer" aria-label={`Question ${q.location}`}>
      <h3>Q{number}: {state}</h3>
      <p className="ag-lead">{q.question}</p>
      {empty && !over && !dirty && <p>{RFP_RUNNING.has(run) ? "ARP has not drafted this answer yet." : run === "failed" ? "ARP stopped before it had an answer to this question." : "The approved answers and the documents do not cover the whole question, so ARP left it blank."}</p>}
      <textarea id={`rfp-answer-${q.id}`} aria-label="Answer" rows={2} value={text} readOnly={!canEdit || over || busy} placeholder={over ? "Left blank" : "Write the answer"} onChange={(e) => onText(e.target.value)} />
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
          <button type="button" className="ag-btn" disabled={busy || !text.trim()} aria-busy={busy} onClick={onSave}>Save answer</button>
        </div>
      ) : empty ? canEdit && (
        <div className="ag-next">
          <button type="button" className="secondary ag-btn" onClick={onLibrary}>Add a document</button>
          {blank}
          <button type="button" className="ag-btn" disabled>Save answer</button>
        </div>
      ) : (
        <div className="ag-dec" data-box="decision">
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
          {canApprove && <button type="button" className="ag-btn" disabled={busy || q.flags.some((f) => !confirmed.includes(f))} aria-busy={busy} onClick={() => onApprove(confirmed)}>Approve</button>}
        </div>
      )}
    </section>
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
      {q.status === "drafted" && q.document_priority === 0 && <p>From approved answers only</p>}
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

const rfpSources = (q: RfpQuestion): Source[] => q.sources.map((s, i) => s.kind === "document"
  ? { key: `${i}`, title: s.title ?? s.file ?? "Document", detail: ["Document", s.page != null && `p. ${s.page}`].filter(Boolean).join(", "), quote: s.quote }
  : { key: `${i}`, title: s.entry_question ?? "Approved answer", detail: `Approved answer, ${s.file ? `${s.file} ${s.location ?? ""}`.trim() : s.source ?? "library"}`, quote: s.quote });
