import type { Answer, LeaveRule, ReviewChange, ReviewMember, ReviewView } from "./reviewApi";
import { EXPOSURE } from "../theme-builder/RatingCells";
import { count } from "../theme-builder/parts";
import type { CompanyRating, ThemeState } from "../theme-builder/themeApi";
import type { TabId } from "../theme-builder/address";

/** The run is not over: it waits, runs, or ended without a result. */
export const RUN_OPEN = new Set<string>(["pending", "running", "cancelled", "failed"]);
export const inList = (r: CompanyRating) => r.decision !== "left_out";
/** A person decided that it belongs, but the run gave no rating: it needs a correction. */
export const noRating = (r: CompanyRating) => r.decision === "belongs" && r.rating === "None";

const CAUSES: Record<ReviewChange["causes"][number], string> = {
  left_index: "Left the index", new_in_index: "New in the index", person: "A person changed it", filters: "Your filters", theme: "New version of the theme", new_report: "New report",
  settings: "Other settings", not_read: "Not read in this review", same_report: "Read again, same report", unknown: "Not known",
};
export const causeText = (c: ReviewChange) => c.causes.map((x) => CAUSES[x]).join(", ");

export const CHANGE_WORDS: Record<ReviewChange["change"], string> = { joins: "Joins", leaves: "Leaves", level: "New level" };
export const levelText = (l: ReviewChange["before"]) => (l === "not_in_index" ? "Not in the index" : EXPOSURE[l]);

export const LEAVE_RULES: [LeaveRule, string][] = [["second", "After two reviews without the business"], ["first", "At the first review without it"], ["ask", "Only when I say so"]];

/** What a change proposes: the answer it would get, or why none. */
export function suggestionText(c: ReviewChange) {
  if (c.automatic) return "Automatic";
  return c.suggestion === "accept" ? "Accept" : c.suggestion === "keep" ? "Keep for now" : "You decide";
}

/** What a decision says of a change; a company that is no longer in the index leaves by itself. */
export function answerText(c: ReviewChange) {
  if (c.automatic) return "Leaves by itself";
  if (c.answer === "accept") return "Accepted";
  if (c.answer === "keep") return c.change === "joins" ? "Left out" : "Kept as before";
  return null;
}

/** The changes a person still has to decide. */
export const undecided = (changes: ReviewChange[]) => changes.filter((c) => !c.automatic && c.answer === null);
export const openChanges = (review: Pick<ReviewView, "summary"> | undefined) => (review ? review.summary.joins.open + review.summary.leaves.open + review.summary.levels.open : 0);

/** What "Accept suggestions" sends: the suggestion of every undecided change that has one. */
export function suggestions(changes: ReviewChange[]) {
  const answers: Record<string, Answer> = {};
  for (const c of undecided(changes)) if (c.suggestion) answers[c.company_id] = c.suggestion;
  return answers;
}

export const decisions = (n: number) => `${n} ${n === 1 ? "change needs" : "changes need"} your decision before you can submit the list.`;

/** "+2 join", "−1 leaves": the verb agrees with the number. */
export const joinText = (n: number) => `+${n} ${n === 1 ? "joins" : "join"}`;
export const leaveText = (n: number) => `−${n} ${n === 1 ? "leaves" : "leave"}`;

/** The members the list gains and loses with the answers given so far; a change that is kept as before or left out does not count. */
export const joined = (s: ReviewView["summary"]) => s.joins.accepted + s.joins.open;
export const left = (s: ReviewView["summary"]) => s.leaves.accepted + s.leaves.open;

/** "Q1 2027": the quarter after the one of the last approval. */
export function nextQuarter(approvedAt: string) {
  const d = new Date(approvedAt);
  const q = Math.floor(d.getUTCMonth() / 3) + 2;
  return q > 4 ? `Q1 ${d.getUTCFullYear() + 1}` : `Q${q} ${d.getUTCFullYear()}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "12 Oct 2026"; the same in every browser. */
export function day(iso: string | null | undefined) {
  if (!iso) return "–";
  const d = new Date(iso);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

/** What a company of a review list does: "Stays, kept", "Joins". */
export const MEMBER_STATUS: Record<ReviewMember["status"], string> = { stays: "Stays", kept: "Stays, kept", level: "Stays, new level", joins: "Joins", leaves: "Leaves" };
export const memberLevel = (r: ReviewMember["rating"]) => (r === "not_in_index" ? "Not in the index" : EXPOSURE[r]);

/** The line about what the run still has to read: "520 of 1,251 companies are read again: 512 with a new report, 8 without a result." */
export function toReadText(t: NonNullable<ReviewView["summary"]["to_read"]>) {
  const read = t.new_filings + t.new_companies + t.again;
  if (read === 0) return "Every company has a result for this review.";
  const parts = [`${t.new_filings.toLocaleString("en")} with a new report`, `${t.new_companies.toLocaleString("en")} without a result`, ...(t.again > 0 ? [`${t.again.toLocaleString("en")} with the same report`] : [])];
  return `${read.toLocaleString("en")} of ${t.all.toLocaleString("en")} ${t.all === 1 ? "company is" : "companies are"} read again: ${parts.join(", ")}.`;
}

/** What still waits for a person before the list can be submitted. `points_open` and `clear_open` come with the review of the results. */
export function openLines(theme: ThemeState, changes: number): { text: string; tab: TabId }[] {
  const r = theme.ratings as typeof theme.ratings & { points_open?: number; clear_open?: number };
  const points = r.points_open ?? r.unclear + r.unclear_levels;
  const lines: [number, string, TabId][] = [[points, count(points, "point to review", "points to review"), "review"], [r.clear_open ?? 0, count(r.clear_open ?? 0, "clear result to approve", "clear results to approve"), "review"], [changes, count(changes, "change to decide", "changes to decide"), "changes"]];
  return lines.filter(([n]) => n > 0).map(([, text, tab]) => ({ text, tab }));
}


/** What the delivery column says of the list that has no review. */
export function listState(theme: ThemeState) {
  const { state, sent_at } = theme.ratings;
  if (sent_at) return `Sent ${day(sent_at)}`;
  if (state === "approved") return theme.last_approved ? `Approved ${day(theme.last_approved.approved_at)}` : "Approved";
  return state === "in_review" ? "Waits for approval" : state === "sent_back" ? "Sent back" : "Not submitted yet";
}

