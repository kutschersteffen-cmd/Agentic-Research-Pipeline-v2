// The Agent screen's rules, kept out of the page so they are testable without rendering it
// (spec 2026-11-21-agent-panel-code-mode, Phase 3).
import type { AskThread, Exploration, InboxRow, PresentationRow, RefineHistoryItem, RefineThread, RefineTurn, TurnThread } from "../types";
import type { Plan } from "./plans";

/** What a suggestion or a run says once its button was pressed (spec calculation-workbench, "In the chat"). */
const PRESSED: Record<string, string> = { SAVED: "Saved as a suggestion.", STARTED: "The calculations are running.", ALREADY_WAITING: "A run is already waiting." };

/** What a card of calculations says once its button was pressed; a new field was added first. */
export const pressedText = (p: { kind?: string; state?: string | null }): string | undefined =>
  p.state ? (p.kind === "new_field" && p.state === "SAVED" ? "Field added, saved as a suggestion." : PRESSED[p.state]) : undefined;

/** The short form of a prepared change: what is true of it now. */
export function proposalNote(p: { kind?: string; state?: string | null } | null | undefined): string {
  if (p?.kind === "suggestion" || p?.kind === "run" || p?.kind === "new_field") return pressedText(p) || "Nothing is changed yet.";
  return p?.state ? "It was sent for approval." : "Nothing is changed yet.";
}

/** A chip: a plan or step status as a person reads it (`awaiting_review` reads `awaiting review`). */
export const chipLabel = (status: string): string => status.replace(/_/g, " ");

/** A thread's title: the brief's first 60 characters. */
export const threadTitle = (brief: string): string => (brief.length > 60 ? `${brief.slice(0, 59).trimEnd()}…` : brief);

/** The script's lines for the Script tab, numbered from 1; a final newline adds no empty line. */
export function scriptLines(script: string): { n: number; text: string }[] {
  const lines = script.split("\n");
  if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
  return lines.map((text, i) => ({ n: i + 1, text }));
}

/** Enter sends the composer; Shift+Enter, or Enter while an input method is composing, types a newline. */
export const sendsComposer = (e: { key: string; shiftKey: boolean; isComposing?: boolean }): boolean =>
  e.key === "Enter" && !e.shiftKey && !e.isComposing;

export type DiffOp = " " | "-" | "+";

/** The body of `diff -u` for two scripts, every line marked " " (both), "-" (only in `a`) or "+" (only in `b`), from
 * a longest common subsequence, with each change's removals before its additions. As in `diff`, a last line without
 * a newline differs from the same text with one. `removed` and `added` count the "-" and "+" lines. */
export function lineDiff(a: string, b: string): { removed: number; added: number; lines: { op: DiffOp; text: string }[] } {
  const split = (s: string) => {
    const parts = s.split("\n");
    const last = parts.pop()!; // "" when the script ends with a newline
    const lines = parts.map((text) => ({ text, key: `${text}\n` }));
    if (last !== "") lines.push({ text: last, key: last });
    return lines;
  };
  const x = split(a);
  const y = split(b);
  // lcs[i][j]: the longest common subsequence of x[i..] and y[j..].
  const lcs = Array.from({ length: x.length + 1 }, () => new Array<number>(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) {
    for (let j = y.length - 1; j >= 0; j--) {
      lcs[i][j] = x[i].key === y[j].key ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }
  const lines: { op: DiffOp; text: string }[] = [];
  let i = 0;
  let j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i].key === y[j].key) {
      lines.push({ op: " ", text: x[i++].text });
      j++;
    } else if (j >= y.length || (i < x.length && lcs[i + 1][j] >= lcs[i][j + 1])) {
      lines.push({ op: "-", text: x[i++].text });
    } else {
      lines.push({ op: "+", text: y[j++].text });
    }
  }
  return { removed: x.length - lcs[0][0], added: y.length - lcs[0][0], lines };
}

/** A step on the Diff tab: `started` once a call is stored for it, `skipped` when the plan ended (done or cancelled)
 * without reaching it, else `planned`. */
export type StepState = "planned" | "started" | "skipped";
export const stepState = (planStatus: string, hasCall: boolean): StepState =>
  hasCall ? "started" : planStatus === "done" || planStatus === "cancelled" ? "skipped" : "planned";

/** A cost as the Audit tab shows it: the API's number unrounded, padded to 2 decimals (1.2 reads $1.20). */
export function usd(n: number | null | undefined): string {
  if (n == null) return "–";
  const s = String(n); // the shortest decimal that is exactly this number
  if (/e/i.test(s)) return `$${n.toFixed(20).replace(/0+$/, "")}`; // 1e-7: plain digits, no exponent
  return `$${(s.split(".")[1] ?? "").length <= 2 ? n.toFixed(2) : s}`;
}

/** The Audit tab's budget line: `spent $x of $y`, or `spent $x, no budget set`. */
export const budgetLine = (spent: number, budget: number | null | undefined): string =>
  budget == null ? `spent ${usd(spent)}, no budget set` : `spent ${usd(spent)} of ${usd(budget)}`;

/** What an inbox row asks of the person. */
export const INBOX_KIND: Record<InboxRow["kind"], string> = { plan_approval: "Approve the plan", step_review: "Review a step", exploration: "Accept the calculation", storyline_review: "Approve the storyline" };

/** What the chat box makes: an answer, a research plan to approve, or a presentation. */
export type Mode = "Ask" | "Plan" | "Present";
export const MODES: Mode[] = ["Ask", "Plan", "Present"];

/** The selected thread: a chat, a plan, an old ask thread (readable only), an exploration, a Refine thread or a Present thread (its
 * report id). A Refine selection's id is `<kind>/<doc_id>` (see `refineDoc`), or "" for the picker. */
export type Selection = { kind: "chat" | "plan" | "ask" | "exploration" | "refine" | "presentation"; id: string } | null;

/** Whether two selections name the same thread: both none, or the same kind and id. Never compares the objects:
 * App builds a new selection on every render. */
export const sameThread = (a: Selection, b: Selection): boolean =>
  a === null || b === null ? a === null && b === null : a.kind === b.kind && a.id === b.id;

export const MODE_LABEL: Record<Mode, string> = { Ask: "Answer", Plan: "Research plan", Present: "Presentation" };

/** `?mode=` of `#/agent`: a mode of the chat box, or a document page (RFP answers, Standard reports, Tasks). An old `explore` link asks: ARP writes code itself when a
 * question needs it. */
export type DocumentPage = "rfp" | "reports" | "agents" | "tasks";
const MODE_PARAM: Record<string, Mode | DocumentPage> = { ask: "Ask", research: "Plan", explore: "Ask", presentation: "Present", rfp: "rfp", reports: "reports", agents: "agents", tasks: "tasks" };

/** The query's mode of an `#/agent` address (`?mode=research&id=…`), null when it has none or an unknown one. */
export const modeOfSearch = (search: string): Mode | DocumentPage | null => MODE_PARAM[new URLSearchParams(search).get("mode") ?? ""] ?? null;

/** The mode an address puts the chat box in: a plan thread plans, a presentation presents, any other thread asks; without a thread
 * the query's, else `Ask`. */
export function addressMode(selected: Selection, search: string): Mode {
  if (selected) return selected.kind === "plan" ? "Plan" : selected.kind === "presentation" ? "Present" : "Ask";
  const param = modeOfSearch(search);
  return param && param !== "rfp" && param !== "reports" && param !== "agents" && param !== "tasks" ? param : "Ask";
}

/** The chat box per mode: its label, placeholder, submit button and the one line of help. */
export const COMPOSER_COPY: Record<Mode, { label: string; submit: string; help: string; placeholder: string }> = {
  Ask: { label: "Question", submit: "Ask", help: "Every figure links to its source.",
    placeholder: "Ask about holdings, companies, reports, votes or engagements" },
  Plan: { label: "Research brief", submit: "Draft plan", help: "Nothing runs until you approve the steps.",
    placeholder: "Describe what to find out, for which companies and from which documents" },
  Present: { label: "Presentation brief", submit: "Draft storyline", help: "Slides wait for your approval.",
    placeholder: "Describe the topic, the audience and the decision the slides should support" },
};

/** What the box says to a person whose role only reads. */
export const READ_ONLY_PLACEHOLDER = "You can read this chat. Asking needs the analyst role.";

/** `#/agent/<plan_id>` selects a plan, `#/agent/chat/<thread_id>` a chat, `#/agent/ask/<thread_id>` an old ask thread, `#/agent/exploration/<id>` an exploration,
 * `#/agent/presentation/<report_id>` a Present thread, `#/agent/refine/<kind>/<doc_id>` a Refine thread and `#/agent/refine`
 * the Refine picker. */
export function agentSelection(params: string[]): Selection {
  if (params[0] === "refine") return { kind: "refine", id: params[1] && params[2] ? `${params[1]}/${params[2]}` : "" };
  if (params[0] === "chat" || params[0] === "ask" || params[0] === "exploration" || params[0] === "presentation") return params[1] ? { kind: params[0], id: params[1] } : null;
  return params[0] ? { kind: "plan", id: params[0] } : null;
}

/** The address params of an Agent selection (the inverse of agentSelection). */
export function agentParams(s: NonNullable<Selection>): string[] {
  if (s.kind === "plan") return [s.id];
  if (s.kind === "refine") return s.id ? ["refine", s.id.slice(0, s.id.indexOf("/")), s.id.slice(s.id.indexOf("/") + 1)] : ["refine"];
  return [s.kind, s.id];
}

/** The link of a thread row in the list pane. */
export const agentHref = (s: NonNullable<Selection>): string => `#/agent/${agentParams(s).map(encodeURIComponent).join("/")}`;

/** Where Ctrl/⌘J goes: the Agent screen with no thread selected, or nowhere for a viewer. */
export const ctrlJTarget = (canAsk: boolean): string | null => (canAsk ? "#/agent" : null);

/** How a row of the list reads: blue while ARP works, amber while it waits for a person, red after a failure. */
export type RowState = "done" | "wait" | "run" | "stopped" | "failed";

/** One row of the list of chats. `created_at` is the time the list sorts by: the newest turn of a chat or a Refine thread. */
export type ThreadRow = { kind: NonNullable<Selection>["kind"]; id: string; title: string; status: string; state: RowState; created_at: string };

const ROW_STATE: Record<string, RowState> = {
  running: "run", approved: "wait", draft: "wait", awaiting_review: "wait", waiting: "wait", failed: "failed", timeout: "failed", cancelled: "stopped", stopped: "stopped",
  gathering: "run", building: "run", storyline_ready: "wait",
};
const rowState = (status: string): RowState => ROW_STATE[status] ?? "done";

/** A Present thread's chip, from its report's status (spec presentation-agent, slice 5). */
export function presentChip(status: string): string {
  if (status === "pending" || status === "planning") return "gathering";
  if (status === "rendering") return "building";
  if (status === "completed") return "ready";
  return status; // storyline_ready reads `storyline ready`; failed
}

/** Chats, old ask threads, plans, explorations, Refine threads and presentations in one list, newest first. An exploration
 * a chat started is part of that chat, so it has no row of its own. */
export function threadRows(lists: {
  chats?: TurnThread[]; asks?: AskThread[]; plans?: Plan[]; explorations?: Exploration[]; refines?: RefineThread[]; presentations?: PresentationRow[];
}): ThreadRow[] {
  const { chats = [], asks = [], plans = [], explorations = [], refines = [], presentations = [] } = lists;
  const owned = new Set(chats.flatMap((c) => c.exploration_ids));
  const row = (kind: ThreadRow["kind"], id: string, title: string, status: string, created_at: string): ThreadRow =>
    ({ kind, id, title, status, state: rowState(status), created_at });
  return [
    ...chats.map((c) => row("chat", c.thread_id, c.title, c.status, c.updated_at)),
    ...asks.map((a) => row("ask", a.thread_id, a.title, a.status, a.created_at)),
    ...plans.map((p) => row("plan", p.id, threadTitle(p.brief), p.status, p.created_at)),
    ...explorations.filter((e) => !owned.has(e.id)).map((e) => row("exploration", e.id, threadTitle(e.question), e.status, e.created_at)),
    ...refines.map((r) => row("refine", `${r.kind}/${r.doc_id}`, r.title, r.status, r.last_turn_at)),
    ...presentations.map((p) => row("presentation", p.report_id, p.title, presentChip(p.status), p.updated_at)),
  ].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
}

/** What waits for the person, one row per thread. An exploration of a chat opens in its chat. */
export function waitingRows(inbox: InboxRow[], chats: TurnThread[] = []): { key: string; title: string; what: string; sel: NonNullable<Selection> | null; href: string }[] {
  const chatOf = new Map(chats.flatMap((c) => c.exploration_ids.map((id) => [id, c] as const)));
  const rows = inbox.map((r) => {
    const chat = r.exploration_id ? chatOf.get(r.exploration_id) : undefined;
    const sel: NonNullable<Selection> | null = chat ? { kind: "chat", id: chat.thread_id }
      : r.plan_id ? { kind: "plan", id: r.plan_id }
      : r.exploration_id ? { kind: "exploration", id: r.exploration_id }
      : r.report_id ? { kind: "presentation", id: r.report_id } : null;
    return { key: sel ? `${sel.kind}:${sel.id}` : r.href, title: chat?.title ?? r.title, what: INBOX_KIND[r.kind], sel, href: sel ? agentHref(sel) : r.href };
  });
  return [...new Map(rows.reverse().map((r) => [r.key, r])).values()].reverse();
}

/** Accept is offered only on a done exploration nobody accepted yet: a failed or timed-out one has no result to accept. */
export const canAccept = (e: Pick<Exploration, "status" | "accepted_at">): boolean => e.status === "done" && e.accepted_at === null;

type Cell = string | number | boolean | null;

/** An exploration's result as a table when it is a non-empty list of flat objects (every value a string, number,
 * boolean or null); columns in first-seen order. Anything else is shown as JSON, so this answers null. */
export function resultTable(result: unknown): { columns: string[]; rows: Cell[][] } | null {
  if (!Array.isArray(result) || result.length === 0) return null;
  const flat = (v: unknown) => v === null || ["string", "number", "boolean"].includes(typeof v);
  const plain = (r: unknown): r is Record<string, unknown> => typeof r === "object" && r !== null && !Array.isArray(r) && Object.values(r).every(flat);
  if (!result.every(plain)) return null;
  const columns = [...new Set(result.flatMap((r) => Object.keys(r)))];
  return { columns, rows: result.map((r) => columns.map((c) => (c in r ? (r[c] as Cell) : null))) };
}

/** How close to the end of the stream, in px, still counts as reading the newest turn. */
const NEAR_END_PX = 80;

/** Whether the stream is scrolled to within `NEAR_END_PX` of its end. */
export const nearEnd = (m: { scrollTop: number; scrollHeight: number; clientHeight: number }): boolean =>
  m.scrollHeight - m.scrollTop - m.clientHeight <= NEAR_END_PX;

/** Whether the reader was at the stream's end before a resize: the last scroll said so (`atEnd`), or the scroll
 * position was within reach of the end as the stream measured before the resize. The second part keeps a fast
 * answer followed: the scroll event of the stream's own follow-down can land after the next turn has already grown
 * the stream, and then reads as scrolled up. */
export const wasNearEnd = (atEnd: boolean, scrollTop: number, before: { scrollHeight: number; clientHeight: number }): boolean =>
  atEnd || nearEnd({ scrollTop, ...before });

/** What the stream does when its content or its box changes size. A reader who was near the end stays there: new
 * content (a turn, `Working…`, an answer) or a box squeezed by a taller composer scrolls it down. A reader who had
 * scrolled up stays put; only new content raises "Jump to latest" (`jump` true), and the button goes once the end is
 * in view (`jump` false). `jump` null leaves the button as it is. */
export function streamResized(r: { wasNearEnd: boolean; contentGrew: boolean; boxShrank: boolean; nowNearEnd: boolean }): {
  scrollToEnd: boolean; jump: boolean | null;
} {
  if (r.wasNearEnd && (r.contentGrew || r.boxShrank)) return { scrollToEnd: true, jump: false };
  if (r.nowNearEnd) return { scrollToEnd: false, jump: false };
  return { scrollToEnd: false, jump: r.contentGrew ? true : null };
}

// Refine threads (spec refine-chat-design, amendment 2026-11-22): one per RFP project or house deck, the chat in the
// stream and the document in the stage.

export type RefineKind = "rfp" | "deck";

/** The document a Refine selection's id names (`<kind>/<doc_id>`), or null for the picker or an unknown kind. */
export function refineDoc(id: string): { kind: RefineKind; docId: string } | null {
  const cut = id.indexOf("/");
  const kind = id.slice(0, cut);
  const docId = id.slice(cut + 1);
  if (kind === "rfp" && rfpId(docId) === null) return null;
  return cut > 0 && docId && (kind === "rfp" || kind === "deck") ? { kind, docId } : null;
}

/** An RFP project id from a route or Refine id: plain digits only, else null. */
export const rfpId = (param: string | undefined): number | null =>
  param !== undefined && /^[0-9]+$/.test(param) ? Number(param) : null;

/** What a Refine thread shows for the signed-in user: a viewer reads the stream and the document only. */
export const refineControls = (canAsk: boolean): { composer: boolean; undo: boolean; picker: boolean; emptyLine: string } =>
  canAsk
    ? { composer: true, undo: true, picker: true, emptyLine: "No changes yet. Type an instruction below." }
    : { composer: false, undo: false, picker: true, emptyLine: "No changes yet." };

/** The composer on a Refine thread: no mode buttons, one label, button and help line. */
export const REFINE_COPY = { label: "Instruction", submit: "Refine",
  help: "Enter sends, Shift+Enter adds a line.", placeholder: "" };
/** The composer on a presentation: the instruction goes to the storyline while it waits for approval, then to the slides. */
export const PRESENT_TURN_COPY = {
  storyline: { label: "Instruction", submit: "Change storyline", help: "Slides wait for your approval.", placeholder: "Describe a change, for example: put the risks first" },
  // Nothing can be changed while ARP works, or when there is nothing to change.
  unknown: { label: "Instruction", submit: "Change storyline", help: "", placeholder: "" }, // not loaded yet, or not found
  drafting: { label: "Instruction", submit: "Change storyline", help: "ARP is drafting the storyline.", placeholder: "" },
  building: { label: "Instruction", submit: "Change slides", help: "ARP is building the slides. You can change them after that.", placeholder: "" },
  failed: { label: "Instruction", submit: "Change storyline", help: "There are no slides to change.", placeholder: "" },
  deck: { label: "Instruction", submit: "Change slides", help: "Changes this presentation. You can undo the last change.", placeholder: "Describe a change, for example: make slide 3 a bar chart" },
};
/** The composer on an RFP: the instruction is about the open question unless it names others. */
export const RFP_TURN_COPY = { label: "Instruction", submit: "Change answer", help: "Every change needs a new approval. You can undo it.", placeholder: "" };
/** The example in the RFP chat box: about the open question, or, with none open, about the answers. */
export const rfpPlaceholder = (number: number | null) => number === null ? "Change the answers, for example: make Q2 shorter" : `Change Q${number}, for example: make it shorter`;
/** The composer while a draft plan's steps are changed: the person says what should be different. */
export const PLAN_CHANGE_COPY = { label: "Change to the plan", submit: "Change plan",
  help: "ARP updates the steps. Nothing runs yet.", placeholder: "Describe the change, for example: also include BASF" };
/** The composer while the stored steps are edited by hand: it waits, so that saving them undoes no change made in words. */
export const PLAN_EDIT_COPY = { ...PLAN_CHANGE_COPY, help: "Save or cancel the steps above first.", placeholder: "The stored steps are open above" };
/** The example in a Refine thread's empty text box, by document kind. */
export const REFINE_PLACEHOLDER: Record<RefineKind, string> = { rfp: "Make every ESG answer shorter", deck: "Make slide 3 a bar chart" };

/** The `history` a turn sends: the thread's newest 5 `done` turns, oldest first. */
export const refineHistory = (turns: Pick<RefineTurn, "message" | "reply" | "status">[]): RefineHistoryItem[] =>
  turns.filter((t) => t.status === "done").slice(-5).map((t) => ({ message: t.message, reply: t.reply }));

/** An id in a result line: `Q<id>` for an RFP question, `Slide <n>` for a deck slide. */
const refineId = (kind: RefineKind, id: number | null): string =>
  id === null ? (kind === "rfp" ? "(no question named)" : "(no slide named)") : kind === "rfp" ? `Q${id}` : `Slide ${id}`;

/** The lines under a finished turn's reply, each only when its list is not empty. */
export function refineResultLines(kind: RefineKind, turn: Pick<RefineTurn, "changed" | "not_changed" | "check_figures">): string[] {
  const ids = (xs: number[]) => xs.map((x) => refineId(kind, x)).join(", ");
  return [
    ...(turn.changed.length ? [`Changed: ${ids(turn.changed)}`] : []),
    ...turn.not_changed.map((n) => `Not changed: ${refineId(kind, n.id)} (${n.reason})`),
    ...(turn.check_figures.length ? [`Check figures: ${ids(turn.check_figures)}`] : []),
  ];
}

/** The newest turn still running on the document (anyone's), if any. */
export const refineRunning = <T extends Pick<RefineTurn, "status">>(turns: T[]): T | null =>
  turns.findLast((t) => t.status === "running") ?? null;

/** The items that carry `changed`: the newest turn's, unless it was undone. */
export function refineChanged(turns: Pick<RefineTurn, "status" | "changed">[]): number[] {
  const last = turns.at(-1);
  return last && last.status !== "undone" ? last.changed : [];
}

/** The stage's progress line while an RFP turn runs. */
export const refineProgress = (t: Pick<RefineTurn, "done" | "total">): string => (t.total > 0 ? `Rewriting… ${t.done} of ${t.total}` : "Rewriting…");

/** What ARP does while a turn runs, with how many answers are done once the server has counted them. */
export const refineWorkText = (kind: RefineKind, t: Pick<RefineTurn, "done" | "total">): string =>
  kind === "deck" ? "ARP changes the slides" : t.total > 0 ? `ARP rewrites the answers, ${t.done} of ${t.total} done` : "ARP reads the answers and decides which ones to change";

/** What shows under the composer or Undo when a write is refused: the API's `detail`, or `Request failed (<status>)`. */
export function refineErrorText(status: number | "network", body: unknown): string {
  const detail = body && typeof body === "object" ? (body as { detail?: unknown }).detail : undefined;
  return typeof detail === "string" && detail ? detail : `Request failed (${status})`;
}

/** A slot whose text does not fit its box, down or across (as `reporting/browser.py` measures it). */
export const overflowing = (el: { scrollHeight: number; clientHeight: number; scrollWidth: number; clientWidth: number }): boolean =>
  el.scrollHeight > el.clientHeight || el.scrollWidth > el.clientWidth;

/** A thread title as the API cuts it: `RFP: <investor>` or `Deck: <report title>`, 60 characters in all. */
export const refineTitle = (kind: RefineKind, name: string): string => `${kind === "rfp" ? "RFP" : "Deck"}: ${name}`.slice(0, 60);
