import { queryOptions } from "@tanstack/react-query";
import type { components } from "../api/schema.gen";
import { typedApi, unwrap } from "../api/typedClient";
import { fieldTitle } from "./fieldNames";
import { queryKeys } from "./queryClient";
import { dateText, dayMonth } from "./runs";
import { storing } from "./storing";

// The Inbox (spec home-inbox-tasks): one task per thing that waits for a person, with the parts to decide. The server builds the
// lists, the buttons and the refusals; the pages only show them.

type S = components["schemas"];
/** The client reads the pair `[one, many]` as a list. */
type Read<T> = Omit<T, "unit"> & { unit?: string[] | null };
export type InboxTask = Read<S["Task"]>;
export type TaskDetail = Read<S["TaskDetail"]> & { unit: string[] | null };
export type TaskPart = S["TaskPart"];
export type InboxPart = S["Part"];
export type PartButton = S["Button"];
export type DoneRow = S["DoneRow"];
export type Decision = S["DecisionIn"];

/** The stored field names in a text, as a person reads them: `Acme, A_ambition_3, 2025` as `Acme, Net zero target, 2025`. */
const readable = (text: string): string => text.split(", ").map(fieldTitle).join(", ");
/** The title of a part. Only values are named after a field; a report can be named after its file. */
const partTitle = (task: string, title: string): string => (/^(values|items:restatement_candidate):/.test(task) ? readable(title) : title);

const readTask = (d: TaskDetail): TaskDetail => {
  const field = d.columns.indexOf("Field");
  return field < 0 ? d : { ...d, parts: d.parts.map((p) => ({ ...p, cells: p.cells.map((c, i) => (i === field ? readable(c) : c)) })) };
};

/** Read again every 30 s while a page shows it; a route change and a decision refresh it too (App). */
export const inboxQuery = queryOptions({
  queryKey: [...queryKeys.inbox, "tasks"], queryFn: async () => unwrap(await typedApi.GET("/api/inbox")), staleTime: Infinity, refetchInterval: 30_000,
});
export const doneQuery = queryOptions({ queryKey: [...queryKeys.inbox, "done"], queryFn: async () => {
  const done = unwrap(await typedApi.GET("/api/inbox/done"));
  return { ...done, rows: done.rows.map((r) => ({ ...r, title: partTitle(r.task, r.title) })) };
} });
export const taskQuery = (id: string) =>
  queryOptions({ queryKey: [...queryKeys.inbox, "task", id], queryFn: async () => readTask(unwrap(await typedApi.GET("/api/inbox/task", { params: { query: { id } } })) as TaskDetail) });
export const partQuery = (task: string, key: string) =>
  queryOptions({ queryKey: [...queryKeys.inbox, "part", task, key], queryFn: async () => {
    const part = unwrap(await typedApi.GET("/api/inbox/part", { params: { query: { task, key } } }));
    return { ...part, title: partTitle(task, part.title) };
  } });

export const sendDecision = (body: Decision) => storing(async () => unwrap(await typedApi.POST("/api/inbox/decisions", { body })));
export const reopenPart = (task: string, key: string, at: string) => storing(async () => unwrap(await typedApi.POST("/api/inbox/reopen", { body: { task, key, at } })));
export const withdrawTask = (task: string) => storing(async () => unwrap(await typedApi.POST("/api/inbox/withdraw", { body: { task } })));

/** `11 companies`, `1 company`; `1` for a task without a unit. */
export const openText = ({ open, unit }: Pick<InboxTask, "open" | "unit">): string => (unit ? `${open.toLocaleString("en-US")} ${unit[open === 1 ? 0 : 1]}` : open.toLocaleString("en-US"));

/** A due date (a day without a time) as `29 Dec`, the same day in every time zone. */
export const dueText = (due: string | null | undefined): string => (due ? dayMonth(`${due}T00:00`) : "");

export const isToday = (iso: string, now = new Date()): boolean => dateText(iso) === dateText(now);

/** The task or part is not there any more. */
export const isGone = (err: unknown): boolean => (err as Error).message.startsWith("404:");
export const isStale = (err: unknown): boolean => (err as Error).message.startsWith("409:");
