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

/** Engagements and votes against per group. `where` says where a company sits (by id or by name); a Topic has engagements only
 * (a meeting row carries no topic), so its votes against read `null`. */
export function statistics(segment: Segment, records: EngagementRecord[], where: (id: string | null | undefined, name: string | null | undefined) => Where, meetings: { company_uuid?: string | null; company_name: string | null; against_items: number }[]): StatRow[] {
  const rows = new Map<string, StatRow>();
  const row = (group: string) => rows.get(group) ?? rows.set(group, { group, engagements: 0, against: segment === "Topic" ? null : 0 }).get(group)!;
  const groupOf = (w: Where) => (segment === "Region" ? w.country : w.sector) || "Unclassified";
  for (const { record, issue } of openIssues(records)) {
    const w = where(record.company_id, record.name);
    row(segment === "Topic" ? issue.theme.replace(/_/g, " ") : groupOf({ ...w, sector: w.sector ?? record.sector ?? null })).engagements += 1;
  }
  if (segment !== "Topic") {
    for (const m of meetings) {
      const r = row(groupOf(where(m.company_uuid, m.company_name)));
      r.against = (r.against ?? 0) + m.against_items;
    }
  }
  return [...rows.values()].filter((r) => r.engagements > 0 || r.against).sort((a, b) => b.engagements - a.engagements || a.group.localeCompare(b.group));
}

export const STAGES: [MilestoneStage, string][] = [
  ["identified", "Identified"], ["contacted", "Contacted"], ["dialogue_opened", "Dialogue opened"],
  ["response_received", "Response received"], ["commitment_made", "Commitment made"], ["commitment_verified", "Commitment verified"],
];

/** Open issues per milestone stage, in the order of `STAGES`. */
export const pipeline = (issues: EngagementIssue[]): { label: string; count: number }[] =>
  STAGES.map(([id, label]) => ({ label, count: issues.filter((i) => i.milestone_stage === id).length }));

/** The figures the cockpit opens with: companies engaged (open issues), meetings voted this year (a meeting with items, none open)
 * and the share of items voted against. */
export function keyFigures(records: EngagementRecord[], meetings: { items: number; open_items: number; against_items: number }[]) {
  const items = meetings.reduce((n, m) => n + m.items, 0);
  const against = meetings.reduce((n, m) => n + m.against_items, 0);
  return {
    companies: new Set(openIssues(records).map((r) => r.record.company_id)).size,
    voted: meetings.filter((m) => m.items > 0 && m.open_items === 0).length,
    againstShare: items > 0 ? Math.round((against / items) * 100) : null,
  };
}

/** Votes this year: the recommendations' final directions of the meetings dated in `year`. */
export function votingThisYear(meetings: { meeting_date: string | null; items: { recommendation: { final_direction: string } | null }[] }[], year: number): { for: number; against: number; abstain: number } {
  const t = { for: 0, against: 0, abstain: 0 };
  for (const m of meetings) {
    if (!m.meeting_date?.startsWith(String(year))) continue;
    for (const i of m.items) {
      const d = i.recommendation?.final_direction;
      if (d === "for") t.for += 1;
      else if (d === "against" || d === "withhold") t.against += 1;
      else if (d === "abstain") t.abstain += 1;
    }
  }
  return t;
}
