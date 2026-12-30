/** The Research Desk's answer table: which rows a chat's last turn shows, and in which words. */
import type { DeskChat, DeskRow, DeskSentence, DeskSource, DeskStage, DeskTurn } from "../types";

/** One row per company: the finished answer's rows, while the turn runs the ones the model has written so far, before that
 * the companies of the chat's scope. */
export function deskRows(chat: Pick<DeskChat, "scope">, turn: DeskTurn, stages: DeskStage[]): DeskRow[] {
  if (turn.answer) return turn.answer.companies ?? [oldRow(chat, turn)];
  const live = stages.find((s) => s.name === "write")?.detail as { companies?: DeskRow[] } | null | undefined;
  return live?.companies ?? chat.scope.filter((s) => s.kind === "company" || s.kind === "upload").map((s) => ({
    ...EMPTY, company_id: s.kind === "company" ? s.ref : null, company_name: s.label, upload_id: s.kind === "upload" ? Number(s.ref) : null,
  }));
}

const EMPTY: DeskRow = {
  company_id: null, company_name: "", upload_id: null, status: "reading", error: null, answer: null, to_check: false, source: null, page: null, sentences: [],
};

/** A question answered before the Desk answered per company: its one answer, as one row. */
function oldRow(chat: Pick<DeskChat, "scope">, turn: DeskTurn): DeskRow {
  const { sentences } = turn.answer!;
  const cited = sentences.flatMap((s) => s.citations).find((c) => c.grounded);
  const only = chat.scope.length === 1 ? chat.scope[0] : null;
  return {
    ...EMPTY, company_id: only?.kind === "company" ? only.ref : null, company_name: only ? only.label : `${chat.scope.length} companies`, status: "answered",
    answer: sentences[0]?.text ?? null, to_check: sentences[0]?.status === "to_check", source: cited?.source ?? null, page: cited?.page ?? null,
    sentences: sentences.map((s) => s.n),
  };
}

export const rowSentences = (row: DeskRow, turn: DeskTurn): DeskSentence[] =>
  turn.answer?.sentences.filter((s) => row.sentences?.includes(s.n)) ?? [];

/** What stands in the Source column of an answered row. A Word or Excel report has no pages. */
export function sourceText(row: DeskRow, sources: DeskSource[]): string {
  if (row.page !== null) return `p. ${row.page}`;
  const kind = sources.find((s) => s.n === row.source)?.kind;
  if (kind === undefined) return "";
  return { report: "Report", upload: "Attached" }[kind] ?? "Saved data";
}

/** What stands in the Answer column of a row without an answer. */
export const ROW_TEXT: Record<Exclude<DeskRow["status"], "answered">, string> = {
  reading: "Reading its reports",
  not_found: "Not found in its reports",
  no_report: "No report in ARP",
  unreadable: "The report could not be read",
  failed: "The language model gave no answer",
};

/** `2 of 6 answered` while the turn runs, `3 of 6 with an answer` after it. */
export function summary(rows: DeskRow[], running: boolean): string {
  const n = rows.filter((r) => (running ? r.status !== "reading" : r.status === "answered")).length;
  return `${n} of ${rows.length} ${running ? "answered" : "with an answer"}`;
}

/** A failed ask or turn in words a person can act on. */
export function problem(error: string): string {
  if (/3 questions running/.test(error)) return "Three of your questions are still running. Ask again when one is done.";
  if (/spend|quota|RESOURCE_EXHAUSTED/i.test(error)) return "The language model has reached its spending limit. Your question is kept, ask again later.";
  if (/^The model call failed/.test(error)) return /connect/i.test(error) ? "The language model could not be reached." : "The language model gave no usable answer.";
  if (error === "interrupted") return "The question was interrupted. Ask it again.";
  return error.replace(/^\d{3}: /, "");
}

/** The table's cells, as the exports and the clipboard take them. */
export const exportRows = (rows: DeskRow[], turn: DeskTurn) => rows.map((r) => ({
  company: r.company_name,
  answer: r.status === "answered" ? r.answer ?? "" : ROW_TEXT[r.status],
  source: turn.sources.find((s) => s.n === r.source)?.filename ?? "",
  page: r.page ?? "",
  check: r.to_check ? "Check against the report" : "",
}));

/** Tab-separated, so a spreadsheet takes it as cells. */
export const tableText = (rows: ReturnType<typeof exportRows>): string =>
  [["Company", "Answer", "Source", "Page", "Check"], ...rows.map((r) => [r.company, r.answer, r.source, String(r.page), r.check])]
    .map((cells) => cells.map((c) => c.replace(/\s+/g, " ")).join("\t")).join("\n");
