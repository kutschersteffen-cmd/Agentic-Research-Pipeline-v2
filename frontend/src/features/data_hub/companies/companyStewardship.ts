import type { S } from "../../../types";
import { dayMonth } from "../../../lib/issuer360";

/** What the company page says about engagements and shareholder meetings. Nothing here reads or draws. */

export type Meeting = S["IssuerMeeting"];
export type MeetingItem = S["IssuerMeetingItem"];
type Engagement = S["WarRoomEngagement"];
type Contact = S["WarRoomHistoryItem"];
export type Activity = { id: string; date: string | null; summary: string };
export type EngagementRow = Engagement & { activities: Activity[] };

const UNDATED = "";
const isPast = (iso: string | null | undefined): boolean => !!iso && iso.slice(0, 10) <= new Date().toISOString().slice(0, 10);
export const isUpcoming = (m: Meeting): boolean => !!m.meeting_date && !isPast(m.meeting_date);

const newestFirst = (a: Activity, b: Activity) => (b.date ?? UNDATED).localeCompare(a.date ?? UNDATED);

/** The engagements with their activities, the one with the newest activity first. An engagement's own start counts as an activity. */
export function engagementRows(engagements: Engagement[], contacts: Contact[]): EngagementRow[] {
  return engagements
    .map((e) => {
      const logged = contacts.filter((c) => c.engagement_id === e.engagement_id).map((c) => ({ id: c.id, date: c.occurred_at, summary: c.summary ?? "—" }));
      const start = e.started_at ? [{ id: `${e.engagement_id}-start`, date: e.started_at, summary: `Engagement started: ${e.theme ?? "no theme"}` }] : [];
      return { ...e, activities: [...logged, ...start].sort(newestFirst) };
    })
    .sort((a, b) => (b.activities[0]?.date ?? UNDATED).localeCompare(a.activities[0]?.date ?? UNDATED));
}

/** The newest activity of any engagement, dated today or earlier. */
export const lastActivity = (rows: EngagementRow[]): Activity | undefined => rows.flatMap((r) => r.activities).filter((a) => isPast(a.date)).sort(newestFirst)[0];

const AGM = /^(annual.*|agm)$/i;
const isAgm = (m: Meeting): boolean => AGM.test(m.meeting_type ?? "");
/** The newest meeting held so far; `meetings` come newest first. */
export const lastMeeting = (meetings: Meeting[]): Meeting | undefined => meetings.find((m) => isPast(m.meeting_date));
export const lastAgm = (meetings: Meeting[]): Meeting | undefined => meetings.find((m) => isPast(m.meeting_date) && isAgm(m));

/** `Annual general meeting` for every way the files write it, else the type as stored. */
export const meetingTypeName = (type: string | null | undefined): string => (AGM.test(type ?? "") ? "Annual general meeting" : type || "Shareholder meeting");
export const meetingName = (m: Meeting): string => meetingTypeName(m.meeting_type);

const VOTE_WORDS: Record<string, string> = { for: "for", against: "against", abstain: "abstained", withhold: "withheld", split: "split" };

/** `11 of 22 against management`, or without such a vote `8 for, 1 abstained`. */
export function voteSummary({ items }: Pick<Meeting, "items">): string {
  const against = items.filter((i) => i.against_management).length;
  if (against) return `${against} of ${items.length} against management`;
  const count = (word: string) => items.filter((i) => (VOTE_WORDS[i.vote?.toLowerCase() ?? ""] ?? "other") === word).length;
  const rest = ["against", "abstained", "withheld", "split", "other"].filter((word) => count(word) > 0);
  return ["for", ...rest].map((word) => `${count(word)} ${word}`).join(", ");
}

/** A meeting we hold only from a fund's own filing: its votes are the fund's, not ours. */
export const sourceNote = (m: Meeting): string => (m.source === "vds" ? "" : ", from the fund filing");

/** `Annual general meeting, 9 items. Our votes: 8 for, 1 abstained.` */
export const meetingSentence = (m: Meeting): string =>
  `${meetingName(m)}${sourceNote(m)}, ${m.items.length} ${m.items.length === 1 ? "item" : "items"}. ${sourceNote(m) ? "Votes" : "Our votes"}: ${voteSummary(m)}.`;

/** Why one would engage now: `11 of 22 votes against management at the AGM on 20 May 2026.`; empty when we cast no such vote at the last meeting we voted at. */
export function againstReason(meetings: Meeting[]): string {
  const last = lastMeeting(meetings.filter((m) => !sourceNote(m)));
  const against = last?.items.filter((i) => i.against_management).length;
  if (!last || !against) return "";
  return `${against} of ${last.items.length} votes against management at the ${isAgm(last) ? "AGM" : "shareholder meeting"} on ${dateText(last.meeting_date)}.`;
}

export const dateText = (iso: string | null | undefined): string => (iso ? dayMonth(iso) : "no date");
