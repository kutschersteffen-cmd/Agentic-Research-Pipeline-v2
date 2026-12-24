import { dayMonth } from "../../../lib/issuer360";
import type { S } from "../../../types";
import { isUpcoming, sourceNote, voteSummary, type Meeting } from "./companyStewardship";

/** What the Stewardship page (spec company-stewardship-page) says about contacts and themes. Nothing here reads or draws. */

export type Page = S["CompanyStewardship"];
export type Engagement = S["StewardshipEngagement"];
export type Contact = S["StewardshipContact"];

export const KIND_WORDS: Record<Contact["kind"], string> = {
  call: "Call", meeting: "Meeting", letter: "Letter", email: "E-mail", shareholder_meeting: "Shareholder meeting", other: "Other contact",
};
export const kindText = (c: Contact): string => KIND_WORDS[c.kind];
/** What we sent or read out, by the kind of contact that has such a text. */
export const SENT_TEXT: Partial<Record<Contact["kind"], string>> = { letter: "Text of the letter", email: "Text of the e-mail", shareholder_meeting: "Our statement" };

/** We spoke with the company: a filled mark; anything written is a ring. */
export const isTalk = (c: Contact): boolean => ["call", "meeting", "shareholder_meeting"].includes(c.kind);
/** A planned step that was due on the day of a contact is what the contact was for, so its tick starts set. */
export const wasDue = (planned: { due?: string | null } | null | undefined, date: string): boolean => !!planned?.due && planned.due <= date;

/** A promise or a next step as it is stored: a text with an optional date, or nothing. */
export const dated = (text: string, due: string) => (text.trim() ? { text, due: due || null } : null);

export const today = (): string => new Date().toISOString().slice(0, 10);
/** The newest contact dated today or earlier; `contacts` come newest first. */
export const lastContact = (contacts: Contact[]): Contact | undefined => contacts.find((c) => c.date && c.date <= today());

/** A contact without a title is named by its summary. */
export const titleOf = (c: Contact): string => c.title || c.summary || kindText(c);
export const summaryOf = (c: Contact): string | null => (c.title ? c.summary : null);

export const contactPath = (companyRef: string, contactId: string): string => `#/companies/${encodeURIComponent(companyRef)}/stewardship/${encodeURIComponent(contactId)}`;

/** The contacts under their year, in the order they come; the undated ones last. */
export function byYear(contacts: Contact[]): [year: string, contacts: Contact[]][] {
  const years = new Map<string, Contact[]>();
  for (const c of contacts) {
    const year = c.date?.slice(0, 4) ?? "No date";
    years.set(year, [...(years.get(year) ?? []), c]);
  }
  return [...years];
}

/** Everyone we spoke with, one row per text of `With`, with the newest date. */
export function people(contacts: Contact[]): { who: string; last: string | null }[] {
  const newest = new Map<string, string | null>();
  for (const c of contacts) if (c.with_whom && !newest.has(c.with_whom)) newest.set(c.with_whom, c.date);
  return [...newest].map(([who, last]) => ({ who, last }));
}

/** The engagements, the one with the newest contact first; without a contact its start counts. */
export function byNewestContact({ engagements, contacts }: Page): Engagement[] {
  const newest = (e: Engagement) => contacts.find((c) => c.engagement_id === e.engagement_id)?.date ?? e.started_at ?? "";
  return [...engagements].sort((a, b) => newest(b).localeCompare(newest(a)));
}

/** A theme without an active objective; `engagementId` when an engagement works on it already. */
export type ThemeWithoutObjective = { theme: string; engagementId?: string };

/** `Due 31 Mar 2027`, or `Late since …` once the day has passed. */
export const isLate = (due: string | null): boolean => !!due && due < today();
export const dueText = (due: string): string => `${isLate(due) ? "Late since" : "Due"} ${dayMonth(due)}`;

/** Our own votes at the meetings held so far. */
export const ownMeetings = (meetings: Meeting[]): Meeting[] => meetings.filter((m) => !sourceNote(m) && m.meeting_date && !isUpcoming(m));

export function votesText({ items }: Pick<Meeting, "items">): string {
  if (items.length === 0) return "No items";
  const against = items.filter((i) => i.against_management).length;
  if (against) return `${against} against`;
  return items.every((i) => i.vote?.toLowerCase() === "for") ? "All for" : voteSummary({ items });
}
