import { dayMonth } from "../../../lib/issuer360.ts";
import { needsOther, type Me } from "../../../lib/reviewKeys.ts";
import type { OutreachDraft, S } from "../../../types";
import { lastContact, type OnePage } from "./engagements.ts";
import { valueText } from "./standards.ts";

/** What the letters of the desk (spec engagement-desk, slice 6) are and say. Nothing here reads or draws. */

/** One letter on an engagement, as `GET /api/stewardship/drafts` gives it. */
export type Draft = OutreachDraft & {
  recipient: string | null; subject: string | null; version: number;
  kept: Record<string, string>; // sentence -> why it stays
  legal_check: S["LegalCheck"] | null;
  legal: "needed" | "not_needed" | "not_linked";
  pressure: { sentence: string; start: number; end: number }[];
  sent_back?: { reason: string; by: string } | null;
};
export type Campaign = S["CampaignOut"];
export type Letter = S["LetterOut"];
export type FindingChange = Pick<S["FindingIn"], "key"> & Partial<S["FindingIn"]>;
/** What is not sent stays as it is. */
export type LetterChange = Pick<S["LetterIn"], "company_uuid"> & Partial<Omit<S["LetterIn"], "findings">> & { findings?: FindingChange[] };
export type Kind = Campaign["kind"];

export const REASONS: Record<Kind, string> = { votes: "After votes against management", themes: "For the themes a company is selected for" };
export const CAMPAIGN_STATES: Record<Campaign["state"], string> = { draft: "Draft", in_review: "With the second person", approved: "Approved", sent: "Sent" };
export const LETTER_STATES: Record<Letter["state"], string> = {
  recipient_missing: "Recipient missing", legal: "Legal has to read it", own_text: "Own text missing", ready: "Ready",
};
export const REPLIES: Record<NonNullable<Letter["reply"]>, string> = { waiting: "Waiting", answered: "Answered", address_not_valid: "Address not valid" };
export const LEGAL_FIRST = "Legal has to read this letter first.";

export const LETTERS = "#/engagements/letters";
export const campaignPath = (id: string): string => `${LETTERS}/${encodeURIComponent(id)}`;

/** Only these are checked, read, sent and counted. */
export const counts = (letter: Letter): boolean => letter.ticked && !letter.left_out;

/** The campaign after a change, whose `answer` holds only the letters that can have changed. */
export function withChanged(seen: Campaign, answer: Campaign): Campaign {
  const changed = new Map(answer.letters.map((l) => [l.company_uuid, l]));
  return { ...answer, letters: seen.letters.map((l) => changed.get(l.company_uuid) ?? l) };
}

/** An approver who wrote nothing of the letter; without a sign-in one person does both. */
export function mayApprove(draft: Draft, me: Me | null): boolean {
  const authors = draft.history.filter((h) => h.action === "created" || h.action === "edited").map((h) => h.by);
  return me?.role === "approver" && !needsOther(me, authors);
}

const ended = (text: string): string => (/[.!?]$/.test(text.trim()) ? text.trim() : `${text.trim()}.`);

/** The first words of a letter, from the record alone: the goal, what falls short with its source, and the next step. */
export function firstWords(page: OnePage): { subject: string; text: string } {
  const last = page.no_reply_days === null ? undefined : lastContact(page.events);
  const until = page.objective?.target_date ? ` by ${dayMonth(page.objective.target_date)}` : "";
  const next = page.next_step?.text === "Check for a reply" ? null : page.next_step;
  const paragraphs = [
    "Dear Sir or Madam,",
    last ? `We wrote to you on ${dayMonth(last.at)} and have not received an answer yet.` : `We are invested in ${page.company} on behalf of our clients.`,
    page.goal && `We ask you for this${until}: ${ended(page.goal)}`,
    page.question && `We would like to know: ${ended(page.question)}`,
    ...page.not_met.map((n) => `We expect: ${ended(n.text)}\nWe found: ${valueText(n.value, n.unit)}${n.source ? ` (source: ${n.source})` : ""}.`),
    next && `As a next step we suggest: ${ended(next.text)}`,
    "We look forward to your answer.",
    `Kind regards${page.lead ? `\n${page.lead}` : ""}`,
  ];
  const goal = page.goal?.replace(/\s*\n\s*/g, " ").trim().replace(/\.$/, "");
  return { subject: goal ? `${last ? "Reminder: " : ""}${goal}` : "", text: paragraphs.filter(Boolean).join("\n\n") };
}
