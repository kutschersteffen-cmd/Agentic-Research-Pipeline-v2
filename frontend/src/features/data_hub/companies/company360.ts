import { dayMonth } from "../../../lib/issuer360";
import type { S } from "../../../types";
import { ESCALATIONS } from "../../stewardiq/desk/engagements";
import { meetingTypeName } from "./companyStewardship";
import { byNewestContact, isLate, kindText, summaryOf, titleOf, today, type Contact, type Engagement, type Page } from "./stewardshipPage";
import { GAP } from "../../../lib/gap.ts";

/** What the Stewardship tab (spec company-360) says about topics, the next meeting and the timeline. Nothing here reads or draws. */

export type Data360 = S["Company360"];
export type Vote = S["OwnVote"];
export type NextMeeting = Data360["next_meeting"] & object;
export type ExpectedItem = S["ExpectedItem"];
type Planned = S["PlannedEngagement"];
export type Escalation = S["Escalation"];
export type Commitment = Engagement["commitments"][number];

export const plural = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`;
const STAGES = Object.keys(ESCALATIONS) as Escalation["step"][];
const stageNumber = (step: Escalation["step"]): number => STAGES.indexOf(step) + 1;

const daysBetween = (from: string, to: string): number => Math.round((Date.parse(to.slice(0, 10)) - Date.parse(from.slice(0, 10))) / 864e5);
/** `today`, `tomorrow`, `in 30 days`. */
export function inDays(date: string): string {
  const n = daysBetween(today(), date);
  return n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`;
}

/** What is overdue on a topic (decision 5): open promises past their date, and objectives past their target date unless delivered. */
function overdueOf(e: Engagement) {
  return { promises: e.promises.filter((p) => isLate(p.due)), objectives: e.step === "Delivered" ? [] : e.objectives.filter((o) => isLate(o.target_date)) };
}
export const overdueCount = (e: Engagement): number => { const o = overdueOf(e); return o.promises.length + o.objectives.length; };

/** The open engagements: those with something overdue first, then the newest contact first. */
export const topicsOf = (page: Page): Engagement[] =>
  byNewestContact(page).filter((e) => e.open).sort((a, b) => Number(overdueCount(b) > 0) - Number(overdueCount(a) > 0));
export const missingTopics = (page: Page) => page.programmes.filter((p) => !p.covered);

/** `Overdue 5 days` or `Open, due 31 Mar 2027` for a commitment; `Verified` and `Missed` as stored. */
export function commitmentText(c: Commitment): string {
  if (c.status === "verified") return "Verified";
  if (c.status === "missed") return "Missed";
  if (c.due && isLate(c.due)) return `Overdue ${plural(daysBetween(c.due, today()), "day")}`;
  return c.due ? `Open, due ${dayMonth(c.due)}` : "Open";
}
export const missedBy = (date: string): string => `Missed by ${plural(daysBetween(date, today()), "day")}`;

/** `1.2 Mt`; below 0.1 Mt in kt, below 1 kt in t. */
export const emissionsShort = (t: number): string => (t >= 100_000 ? `${(t / 1e6).toFixed(1)} Mt` : t >= 1_000 ? `${Math.round(t / 1e3)} kt` : `${Math.round(t)} t`);
export const emissionsText = (t: number): string => `${emissionsShort(t)} CO₂e`;

export const EXPECTED_WORDS: Record<NonNullable<ExpectedItem["expected"]>, string> = { for: "For", against: "Against", abstain: "Abstain", withhold: "Withhold", refer: "Refer" };

/** Items a topic touches or that are not `for` first, then by item number. */
export function itemsInOrder(items: ExpectedItem[]): ExpectedItem[] {
  const first = (i: ExpectedItem) => i.engagement_ids.length > 0 || i.expected !== "for";
  return [...items].sort((a, b) => Number(first(b)) - Number(first(a)) || (a.item_number ?? "").localeCompare(b.item_number ?? "", undefined, { numeric: true }));
}
/** Proxy Desk disagrees with an escalation: it recommends something other than against (withhold counts as against). */
export const stillRecommends = (i: ExpectedItem): string | null =>
  i.because === "escalation" && i.recommendation && i.recommendation !== "against" && i.recommendation !== "withhold" ? EXPECTED_WORDS[i.recommendation] : null;

const VOTED: Record<string, string> = { for: "Voted for", against: "Voted against", abstain: "Abstained", withhold: "Withheld", split: "Split vote" };
export const voteWord = (vote: string): string => { const v = vote.toLowerCase().replace(/_/g, " "); return VOTED[v] ?? `Voted ${v}`; };

// The timeline

export type Icon = "call" | "meeting" | "letter" | "email" | "shareholder_meeting" | "escalation" | "vote" | "planned";
type Word = { text: string; amber?: boolean };
type Detail =
  | { kind: "contact"; contact: Contact; promises: string[] }
  | { kind: "escalation"; entry: Escalation; theme: string }
  | { kind: "vote"; vote: Vote; topics: string[] }
  | { kind: "votes"; votes: Vote[] }
  | { kind: "coming"; meeting: NextMeeting }
  | { kind: "planned"; plan: Planned };
export type Filter = "all" | "aligned" | "gaps" | "engagements" | "agm";
export type TimelineEvent = {
  id: string; date: string | null; icon: Icon; large: boolean; headline: string; words: Word[]; sub: string; first: string | null;
  tags: Filter[]; detail: Detail; text: string;
  /** The stored time of an escalation, so two on one day keep their order. */
  at?: string | null;
};
export type Section = { heading: string; events: TimelineEvent[] };

const firstSentence = (text: string | null | undefined): string | null => text?.trim().split(/(?<=[.!?])\s/)[0] || null;
const CONTACT_ICON: Record<Contact["kind"], Icon> = { call: "call", meeting: "meeting", shareholder_meeting: "shareholder_meeting", other: "meeting", letter: "letter", email: "email" };

function contactEvents(page: Page): TimelineEvent[] {
  const promises = (id: string) => page.engagements.flatMap((e) => e.commitments).filter((c) => c.contact_id === id).map((c) => c.text);
  return page.contacts.map((c) => {
    const made = promises(c.contact_id);
    const headline = made.length ? `Promised: ${made.join("; ")}` : titleOf(c);
    return {
      id: `contact-${c.contact_id}`, date: c.date?.slice(0, 10) ?? null, icon: CONTACT_ICON[c.kind], large: made.length > 0, headline, words: [],
      sub: [kindText(c), c.theme].join(GAP), first: firstSentence(summaryOf(c) ?? c.notes), tags: ["engagements"],
      detail: { kind: "contact", contact: c, promises: made }, text: [c.title, c.summary, c.notes, c.with_whom, ...made].join(" "),
    };
  });
}

const escalationEvents = (page: Page): TimelineEvent[] =>
  page.engagements.flatMap((e) => e.escalation.map((entry, n) => ({
    id: `escalation-${e.engagement_id}-${n}`, date: entry.at?.slice(0, 10) ?? null, at: entry.at, icon: "escalation" as const, large: true,
    headline: `Escalated: ${ESCALATIONS[entry.step]}`, words: [{ text: `Stage ${stageNumber(entry.step)} of ${STAGES.length}` }],
    sub: `Escalation${GAP}${e.theme}`, first: firstSentence(entry.reason), tags: ["engagements" as const],
    detail: { kind: "escalation" as const, entry, theme: e.theme }, text: [ESCALATIONS[entry.step], e.theme, entry.reason, entry.owner].join(" "),
  })));

function voteEvents(votes: Vote[], themesOf: (ids: string[]) => string[]): TimelineEvent[] {
  const events: TimelineEvent[] = [];
  const together = new Map<string, Vote[]>();
  for (const v of votes) {
    if (v.link === "standalone" && !v.against_management) { together.set(v.meeting_id, [...(together.get(v.meeting_id) ?? []), v]); continue; }
    const large = v.link === "gap" || v.against_management;
    const topics = themesOf(v.engagement_ids);
    events.push({
      id: `vote-${v.meeting_id}-${v.item_id}`, date: v.date.slice(0, 10), icon: "vote", large, headline: v.description ?? `Item ${v.item_number ?? ""}`.trim(),
      words: [{ text: voteWord(v.vote) }, ...(v.link === "gap" ? [{ text: "Gap", amber: true }] : [])],
      sub: [meetingTypeName(v.meeting_type), ...topics].join(GAP), first: firstSentence(v.rationale), tags: ["agm", ...(v.link === "gap" ? ["gaps" as const] : v.link === "aligned" ? ["aligned" as const] : [])],
      detail: { kind: "vote", vote: v, topics }, text: [v.description, v.item_number, v.rationale, v.gap_reason, ...topics].join(" "),
    });
  }
  for (const [meetingId, rows] of together) {
    events.push({
      id: `votes-${meetingId}`, date: rows[0].date.slice(0, 10), icon: "vote", large: false, headline: `Voted with management on ${plural(rows.length, "other item")}`,
      words: [], sub: meetingTypeName(rows[0].meeting_type), first: null, tags: ["agm"], detail: { kind: "votes", votes: rows }, text: rows.map((v) => `${v.item_number} ${v.description}`).join(" "),
    });
  }
  return events;
}

const upcomingEvents = ({ next_meeting: next, planned }: Data360): TimelineEvent[] => [
  ...(next ? [{
    id: "coming-meeting", date: next.date.slice(0, 10), icon: "vote" as const, large: true, headline: meetingTypeName(next.meeting_type), words: [{ text: "Upcoming" }],
    sub: `Shareholder meeting${GAP}${plural(next.items.length, "item")}`, first: null, tags: ["agm" as const], detail: { kind: "coming" as const, meeting: next }, text: next.items.map((i) => i.description).join(" "),
  }] : []),
  ...planned.map((p) => ({
    id: `planned-${p.engagement_id}-${p.date}`, date: p.date.slice(0, 10), icon: "planned" as const, large: true, headline: p.text, words: [{ text: "Upcoming" }],
    sub: ["Planned engagement", p.with_whom && `with ${p.with_whom}`].filter(Boolean).join(GAP), first: null, tags: ["engagements" as const], detail: { kind: "planned" as const, plan: p }, text: `${p.text} ${p.with_whom ?? ""}`,
  })),
];

/** Every event on one list: the coming ones first (soonest first), then the past ones under their year, newest first; the undated last. */
export function timelineOf(page: Page, data: Data360): Section[] {
  const themesOf = (ids: string[]) => ids.map((id) => page.engagements.find((e) => e.engagement_id === id)?.theme).filter((t): t is string => !!t);
  const upcoming = upcomingEvents(data).sort((a, b) => a.date!.localeCompare(b.date!));
  const past = [...contactEvents(page), ...escalationEvents(page), ...voteEvents(data.votes, themesOf)].sort((a, b) => (b.at ?? b.date ?? "").localeCompare(a.at ?? a.date ?? ""));
  const sections: Section[] = upcoming.length ? [{ heading: "Coming up", events: upcoming }] : [];
  for (const event of past) {
    const heading = event.date?.slice(0, 4) ?? "No date";
    const last = sections[sections.length - 1];
    if (last?.heading === heading) last.events.push(event); else sections.push({ heading, events: [event] });
  }
  return sections;
}

export const FILTERS: [Filter, string][] = [["all", "All events"], ["aligned", "Linked / aligned"], ["gaps", "Gaps"], ["engagements", "Engagements & escalations"], ["agm", "AGM votes"]];

export function voteCounts(votes: Vote[]) {
  const count = (link: Vote["link"]) => votes.filter((v) => v.link === link).length;
  return { aligned: count("aligned"), gaps: count("gap"), standalone: count("standalone") };
}
