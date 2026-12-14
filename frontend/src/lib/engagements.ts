/** Engagements and thematic universes (spec stewardiq-stewardos, slice 7): the rules the page applies to what the API answers. Pure, so testable. */
import type { EngagementIssue, EngagementRecord, ProgrammeDetail, Worklist, WorklistRow } from "../types";
import { dayMonth as dateText } from "./issuer360.ts";

export type IssueRef = { record: EngagementRecord; issue: EngagementIssue };

const isOpen = (i: Pick<EngagementIssue, "status">) => i.status === "open" || i.status === "stalled";
const words = (s: string) => s.replace(/_/g, " ");
/** `14 May` and `May 2025`, from the `14 May 2025` the votes helper writes (UTC). */
const dayOnly = (iso: string) => dateText(iso).replace(/ \d{4}$/, "");
const monthYear = (iso: string) => dateText(iso).replace(/^\d+ /, "");

const issuesOf = (records: EngagementRecord[]): IssueRef[] => records.flatMap((record) => record.issues.map((issue) => ({ record, issue })));
const byDate = (iso: (r: IssueRef) => string) => (a: IssueRef, b: IssueRef) => iso(b).localeCompare(iso(a));

/** Issues with status open or stalled, newest `opened_at` first. */
export const openIssues = (records: EngagementRecord[]): IssueRef[] => issuesOf(records).filter((r) => isOpen(r.issue)).sort(byDate((r) => r.issue.opened_at));

const closedAt = ({ issue }: IssueRef) => issue.milestone_history.at(-1)?.changed_at ?? issue.opened_at;
/** Issues with status resolved or closed, the last milestone change first. */
export const closedIssues = (records: EngagementRecord[]): IssueRef[] => issuesOf(records).filter((r) => !isOpen(r.issue)).sort(byDate(closedAt));
export const closedMonth = (r: IssueRef) => monthYear(closedAt(r));

/** "<milestone> · <escalation> · opened d Mon yyyy". */
export const issueLine = (i: EngagementIssue) => `${words(i.milestone_stage)} · ${words(i.escalation_stage)} · opened ${dateText(i.opened_at)}`;

/** "last contact d Mon yyyy" from the newest correspondence entry, else null. */
export function lastContact(i: EngagementIssue): string | null {
  const newest = [...i.correspondence].sort((a, b) => b.date.localeCompare(a.date))[0];
  return newest ? `last contact ${dateText(newest.date)}` : null;
}

export type Call = { key: string; day: string; head: string; summary: string; loggedBy: string | null };
/** The newest correspondence entries over all records. */
export const recentCalls = (records: EngagementRecord[], n = 10): Call[] =>
  records
    .flatMap((r) => r.issues.flatMap((i) => i.correspondence.map((c) => ({ c, name: r.name }))))
    .sort((a, b) => b.c.date.localeCompare(a.c.date))
    .slice(0, n)
    .map(({ c, name }) => ({ key: c.entry_id, day: dayOnly(c.date), head: `${name} · ${c.type}`, summary: c.summary, loggedBy: c.logged_by || null }));

/** The highest-scoring companies with no open engagement. */
export const engageNext = (w: Worklist, n = 10): WorklistRow[] =>
  w.rows.filter((r) => r.open_engagements === 0).sort((a, b) => b.score - a.score).slice(0, n);

/** The worklist's `as_of` plus the days to the next meeting, as `d Mon yyyy`; "–" when there is none. */
export function nextMeeting(asOf: string, m: WorklistRow["next_meeting"]): string {
  if (!m) return "–";
  const d = new Date(`${asOf.slice(0, 10)}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + m.days);
  return dateText(d.toISOString());
}

export type MergeMode = "union" | "intersection";
export type MergedRow = { issuer_id: string; company: string; universes: string; status: "confirmed" | "proposed" };
/** The companies of the ticked programmes (members proposed or confirmed), as a union or an intersection by issuer. */
export function mergeUniverses(ticked: ProgrammeDetail[], mode: MergeMode): MergedRow[] {
  const held = ticked.map((p) => new Map(p.members.filter((m) => m.status !== "ended").map((m) => [m.issuer_id, m])));
  const ids = [...new Set(held.flatMap((h) => [...h.keys()]))].filter((id) => mode === "union" || held.every((h) => h.has(id)));
  return ids
    .map((id) => {
      const holders = ticked.flatMap((p, i) => (held[i].has(id) ? [{ name: p.name, member: held[i].get(id)! }] : []));
      return {
        issuer_id: id,
        company: holders[0].member.company,
        universes: holders.map((h) => h.name).join(", "),
        status: holders.every((h) => h.member.status === "confirmed") ? ("confirmed" as const) : ("proposed" as const),
      };
    })
    .sort((a, b) => a.company.localeCompare(b.company));
}
