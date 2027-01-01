import { useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import { Icon } from "../../components/Icon";
import { LoadError } from "../../components/LoadError";
import { Fold } from "../../components/workbench/Fold";
import { agentHref } from "../../lib/agent";
import { askErrorText } from "../../lib/askError";
import { ACTIVE, taskHref, type PlanStatus } from "../../lib/plans";
import { queryKeys } from "../../lib/queryClient";
import { dateText } from "../../lib/runs";
import { useListSearch } from "../../lib/useListSearch";
import type { S } from "../../types";

const POLL_MS = 5000;
const PLAN_STATUS: Record<PlanStatus, string> = {
  draft: "Your approval", approved: "Approved", running: "Running", awaiting_review: "Your review", done: "Done", failed: "Failed", cancelled: "Stopped",
};
const EXAMPLE = `# Collect climate data

Goal: checked values with their source.

## Steps

1. Read the new reports of the project ESG.
2. Decide the doubtful values.
3. List what is missing, with the reason.`;

const one = (taskId: string) => ({ params: { path: { task_id: taskId } } });
/** `file.text()` would replace every byte that is not UTF-8 without a word, and a stored version never changes. */
const readText = async (file: File) => {
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    throw new Error("The file is not saved as UTF-8 text. Save it as UTF-8 and upload it again.");
  }
};
const saveFile = async ({ taskId, file }: { taskId?: string; file: File }) => {
  const body = { text: await readText(file) };
  return unwrap(taskId ? await typedApi.POST("/api/tasks/{task_id}/versions", { ...one(taskId), body }) : await typedApi.POST("/api/tasks", { body }));
};
const draftPlan = async (taskId: string) => unwrap(await typedApi.POST("/api/tasks/{task_id}/plan", one(taskId))) as { id: string };

/** A button that opens the file chooser for one task file. */
function FileButton({ label, primary, disabled, about, onFile }: { label: string; primary?: boolean; disabled: boolean; about?: string; onFile: (file: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" className={primary ? "ag-btn" : "secondary ag-btn"} disabled={disabled} aria-describedby={about} onClick={() => input.current?.click()}>{primary && <Icon name="Upload" />}{label}</button>
      <input ref={input} type="file" hidden aria-label={label} accept=".md,.txt" onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) onFile(file); }} />
    </>
  );
}

/** Tasks a person wrote down as a file (spec task-files): the list, or the text of the one in the address. */
export function TasksPage({ taskId, version, canEdit }: { taskId: string | null; version: number | null; canEdit: boolean }) {
  return taskId === null ? <TaskList canEdit={canEdit} /> : <TaskText taskId={taskId} version={version} />;
}

function TaskList({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const tasks = useQuery({ queryKey: [...queryKeys.agentLists, "tasks"], queryFn: async () => unwrap(await typedApi.GET("/api/tasks")),
    refetchInterval: (q) => (q.state.data?.some((t) => ACTIVE.has(t.plan_status as PlanStatus)) ? POLL_MS : false) });
  const onSettled = () => queryClient.invalidateQueries({ queryKey: queryKeys.agentLists });
  const save = useMutation({ mutationFn: saveFile, onSettled });
  const draft = useMutation({ mutationFn: draftPlan, onSettled });
  const upload = (what: { taskId?: string; file: File }) => { draft.reset(); save.mutate(what); };
  // On the call, not on the mutation: a person who left the page meanwhile is not taken to the plan.
  const draftFrom = (taskId: string) => { save.reset(); draft.mutate(taskId, { onSuccess: (plan) => { window.location.hash = agentHref({ kind: "plan", id: plan.id }); } }); };
  const { shown, search } = useListSearch(tasks.data ?? [], (t) => t.name, "Find a task");
  const busy = save.isPending || draft.isPending;
  const error = save.error ?? draft.error;
  return (
    <>
      <div className="ag-tasks-head">
        <p className="ag-lead">A task file describes the steps of one activity. Everyone who can read in ARP can read it.</p>
        {canEdit && <FileButton label="Upload a task file" primary disabled={busy} onFile={(file) => upload({ file })} />}
      </div>
      {draft.isPending && <p className="ag-work" role="status">ARP is drafting the plan.</p>}
      {error && <p className="error-text" role="alert">{askErrorText(error)}</p>}
      {tasks.data === undefined ? (tasks.error ? <LoadError what="The tasks" error={tasks.error} /> : <p className="ag-lead loading" role="status">Loading the tasks…</p>)
        : tasks.data.length === 0 ? <p>No task yet. Upload a file that describes one.</p> : (
        <>
          {search}
          <div className="scroll-box ag-tasks" role="region" aria-label="Tasks" tabIndex={0}>
            <table className="data-table phone-rows">
              <thead><tr><th>Task</th><th>Version</th><th>Steps</th><th>Uploaded</th><th>Plan</th>{canEdit && <th><span className="visually-hidden">Actions</span></th>}</tr></thead>
              <tbody>{shown.map((t) => <TaskRow key={t.task_id} task={t} canEdit={canEdit} busy={busy} onVersion={(file) => upload({ taskId: t.task_id, file })} onDraft={() => draftFrom(t.task_id)} />)}</tbody>
            </table>
          </div>
        </>
      )}
      <Fold title="What the file looks like"><pre className="mono ag-task-text">{EXAMPLE}</pre></Fold>
    </>
  );
}

function TaskRow({ task: t, canEdit, busy, onVersion, onDraft }: { task: S["TaskRow"]; canEdit: boolean; busy: boolean; onVersion: (file: File) => void; onDraft: () => void }) {
  const status = t.plan_status as PlanStatus | null;
  const state = status === "draft" ? "awaiting_review" : status; // both wait for a person
  return (
    <tr>
      <td data-label="Task"><a id={t.task_id} href={taskHref(t.task_id)}>{t.name}</a></td>
      <td data-label="Version">{t.version}</td>
      <td data-label="Steps">{t.steps}</td>
      <td data-label="Uploaded">{dateText(new Date(t.uploaded_at))}, {t.uploaded_by}</td>
      <td data-label="Plan">{t.plan_id && status ? <a className={`ag-plan-${state}`} href={agentHref({ kind: "plan", id: t.plan_id })}>{PLAN_STATUS[status]}</a> : "–"}</td>
      {canEdit && (
        <td data-label="">
          <div className="ag-task-actions">
            <button type="button" className="secondary ag-btn" disabled={busy} aria-describedby={t.task_id} onClick={onDraft}>Draft a plan</button>
            <FileButton label="New version" disabled={busy} about={t.task_id} onFile={onVersion} />
          </div>
        </td>
      )}
    </tr>
  );
}

function TaskText({ taskId, version }: { taskId: string; version: number | null }) {
  const task = useQuery({ queryKey: ["agent", "task", taskId, version], queryFn: async () =>
    unwrap(await typedApi.GET("/api/tasks/{task_id}", { params: { path: { task_id: taskId }, query: { version: version ?? undefined } } })) });
  const t = task.data;
  return (
    <>
      <p className="ag-lead"><a href="#/agent?mode=tasks">All tasks</a></p>
      {t ? (
        <>
          <h2>{t.name}</h2>
          <p className="ag-lead">Version {t.version}, uploaded {dateText(new Date(t.uploaded_at))} by {t.uploaded_by}</p>
          <pre className="ag-task-text">{t.text}</pre>
        </>
      ) : task.error ? <LoadError what="The task" error={task.error} /> : <p className="ag-lead loading" role="status">Loading the task…</p>}
    </>
  );
}
