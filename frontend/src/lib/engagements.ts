/** Engagements and thematic universes (spec stewardiq-stewardos, slice 7): the rules the page applies to what the API answers. Pure, so testable. */
import type { EngagementIssue, EngagementRecord, ProgrammeDetail } from "../types";

export type IssueRef = { record: EngagementRecord; issue: EngagementIssue };

const isOpen = (i: Pick<EngagementIssue, "status">) => i.status === "open" || i.status === "stalled";

const issuesOf = (records: EngagementRecord[]): IssueRef[] => records.flatMap((record) => record.issues.map((issue) => ({ record, issue })));
const byDate = (iso: (r: IssueRef) => string) => (a: IssueRef, b: IssueRef) => iso(b).localeCompare(iso(a));

/** Issues with status open or stalled, newest `opened_at` first. */
export const openIssues = (records: EngagementRecord[]): IssueRef[] => issuesOf(records).filter((r) => isOpen(r.issue)).sort(byDate((r) => r.issue.opened_at));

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
