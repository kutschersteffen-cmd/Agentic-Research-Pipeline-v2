import type { EngagementIssue, EngagementRecord, MilestoneStage } from "../types";
import { openIssues } from "./engagements.ts";

// The StewardIQ cockpit (spec research-workbench, slice 7): the rules the page applies to what the API answers. Pure, so testable.

const WINDOW_DAYS = 30;

/** Today and today + 30 days as `yyyy-mm-dd` (local date), the window of the two "Upcoming" tables. */
export function windowOf(now: Date): { from: string; to: string } {
  const day = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const end = new Date(now);
  end.setDate(end.getDate() + WINDOW_DAYS);
  return { from: day(now), to: day(end) };
}

export const inWindow = (iso: string | null | undefined, w: { from: string; to: string }) => !!iso && iso.slice(0, 10) >= w.from && iso.slice(0, 10) <= w.to;

export type NextAction = { key: string; company: string; theme: string; action: string; due: string };

/** The open issues whose earliest open commitment or objective target date falls in the window, soonest first. */
export function upcomingEngagements(records: EngagementRecord[], w: { from: string; to: string }): NextAction[] {
  const rows: NextAction[] = [];
  for (const { record, issue } of openIssues(records)) {
    const dated = [
      ...issue.commitments.filter((c) => c.status === "open").map((c) => ({ action: c.text, due: c.target_date ?? "" })),
      ...issue.objectives.filter((o) => o.status !== "closed" && o.status !== "achieved").map((o) => ({ action: o.description, due: o.target_date ?? "" })),
    ].filter((a) => inWindow(a.due, w)).sort((a, b) => a.due.localeCompare(b.due));
    if (dated[0]) rows.push({ key: `${record.company_id}/${issue.issue_id}`, company: record.name, theme: issue.theme, action: dated[0].action, due: dated[0].due.slice(0, 10) });
  }
  return rows.sort((a, b) => a.due.localeCompare(b.due));
}

export type Segment = "Region" | "Sector" | "Topic";
export const SEGMENTS: Segment[] = ["Region", "Sector", "Topic"];

export type Where = { sector: string | null; country: string | null };
export type StatRow = { group: string; engagements: number; against: number | null };

const REGIONS = new Intl.DisplayNames(["en"], { type: "region" });
/** "DE" as "Germany"; the vote files also carry whole names, which stay. */
const countryName = (code: string) => (/^[A-Z]{2}$/.test(code) ? (REGIONS.of(code) ?? code) : code);

/** Engagements and votes against management per group, most engagements first, then most votes against. `where` says where a
 * company sits (by id or by name), `votes` are the vote figures by country or sector; a Topic has engagements only, so its votes
 * against read `null`. */
export function statistics(segment: Segment, records: EngagementRecord[], where: (id: string | null | undefined, name: string | null | undefined) => Where, votes: { key: string; against_management: number }[]): StatRow[] {
  const rows = new Map<string, StatRow>();
  const row = (group: string) => rows.get(group) ?? rows.set(group, { group, engagements: 0, against: segment === "Topic" ? null : 0 }).get(group)!;
  const groupOf = (w: Where) => (segment === "Region" ? countryName(w.country ?? "") : w.sector) || "Unclassified";
  for (const { record, issue } of openIssues(records)) {
    const w = where(record.company_id, record.name);
    row(segment === "Topic" ? issue.theme.replace(/_/g, " ") : groupOf({ ...w, sector: w.sector ?? record.sector ?? null })).engagements += 1;
  }
  if (segment !== "Topic") {
    for (const v of votes) {
      const r = row(segment === "Region" ? countryName(v.key) : v.key);
      r.against = (r.against ?? 0) + v.against_management; // a country can come as code and as name
    }
  }
  return [...rows.values()].filter((r) => r.engagements > 0 || r.against).sort((a, b) => b.engagements - a.engagements || (b.against ?? 0) - (a.against ?? 0) || a.group.localeCompare(b.group));
}

export const STAGES: [MilestoneStage, string][] = [
  ["identified", "Identified"], ["contacted", "Contacted"], ["dialogue_opened", "Dialogue opened"],
  ["response_received", "Response received"], ["commitment_made", "Commitment made"], ["commitment_verified", "Commitment verified"],
];

/** Open issues per milestone stage, in the order of `STAGES`. */
export const pipeline = (issues: EngagementIssue[]): { label: string; count: number }[] =>
  STAGES.map(([id, label]) => ({ label, count: issues.filter((i) => i.milestone_stage === id).length }));

export const companiesEngaged = (records: EngagementRecord[]) => new Set(openIssues(records).map((r) => r.record.company_id)).size;
