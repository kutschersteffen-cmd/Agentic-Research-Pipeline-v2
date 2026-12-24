import type { S } from "../../../types";
import { logPath } from "./contacts.ts";
import { engagementPath, newEngagementPath } from "./engagements.ts";
import { campaignPath } from "./letters.ts";
import { reportPath } from "./reports/reports.ts";
import { TRACKER } from "./tracker.ts";

/** What the page Today (spec today-categories) says about a line. Nothing here reads or draws. */

export type Line = S["WaitingLine"];
export type Category = Line["category"];

/** The most urgent first. */
export const CATEGORIES: Record<Category, string> = {
  missed: "Missed timelines", approaching: "Approaching timelines", no_reply: "No reply", stalled: "Stalled",
  shareholder_meetings: "Upcoming AGMs", meetings: "Meetings", approvals: "Approvals",
};
export const EMPTY: Record<Category, string> = {
  missed: "Nothing is late.", approaching: "Nothing is due in this time.", no_reply: "No letter or e-mail waits for an answer.", stalled: "Every engagement has moved or has a next date.",
  shareholder_meetings: "No shareholder meeting is known for the next 90 days.", meetings: "No meeting is planned, and none is without an entry.", approvals: "Nothing waits for an approval.",
};
export const SECTIONS = Object.keys(CATEGORIES) as Category[];
export const COUNTED = SECTIONS.filter((c) => c !== "approvals");

/** The lines without what is due later than `days` from now. */
export const within = (lines: Line[], days: number): Line[] => lines.filter((l) => l.category !== "approaching" || (l.days ?? 0) <= days);

export const lineKey = (l: Line): string => [l.kind, l.engagement_id, l.meeting_id, l.event_id, l.report_id, l.campaign_id, l.due, l.text].join(" ");

const DAYS: Record<Category, (days: string) => string> = {
  missed: (d) => `${d} late`, approaching: (d) => `in ${d}`, no_reply: (d) => `for ${d}`, stalled: (d) => `for ${d}`,
  shareholder_meetings: (d) => `in ${d}`, meetings: (d) => `in ${d}`, approvals: (d) => d,
};

export function daysText({ category, kind, days }: Line): string {
  if (days === 0) return "today";
  const counted = days === 1 ? "1 day" : `${days} days`;
  return kind === "unlogged" || kind === "not_in_tracker" ? `${counted} ago` : DAYS[category](counted);
}

/** Where the button of a line leads. The page of the engagement holds everything but the contact form and the vote. */
export function actPath(l: Line): string {
  if (l.kind === "shareholder_meeting") return `#/proxybeacon?meeting=${encodeURIComponent(l.meeting_id!)}`;
  if (l.kind === "not_in_tracker") return TRACKER;
  if (l.report_id) return reportPath(l.report_id);
  if (l.campaign_id) return campaignPath(l.campaign_id);
  if (l.action === "Log contact") return logPath({ company: l.company_uuid, engagement: l.engagement_id ?? undefined, date: l.kind === "unlogged" ? l.due : undefined });
  if (!l.engagement_id) return newEngagementPath(l.company_uuid ?? undefined);
  if (l.kind === "letter" || l.kind === "legal_check") return engagementPath(l.engagement_id, "letter");
  return engagementPath(l.engagement_id, l.action === "Prepare" ? "prepare" : undefined);
}
