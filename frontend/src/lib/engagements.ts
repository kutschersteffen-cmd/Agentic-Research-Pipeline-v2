/** Engagements (spec stewardiq-stewardos, slice 7): the rules the page applies to what the API answers. Pure, so testable. */
import type { EngagementIssue, EngagementRecord } from "../types";

export type IssueRef = { record: EngagementRecord; issue: EngagementIssue };

const isOpen = (i: Pick<EngagementIssue, "status">) => i.status === "open" || i.status === "stalled";

const issuesOf = (records: EngagementRecord[]): IssueRef[] => records.flatMap((record) => record.issues.map((issue) => ({ record, issue })));
const byDate = (iso: (r: IssueRef) => string) => (a: IssueRef, b: IssueRef) => iso(b).localeCompare(iso(a));

/** Issues with status open or stalled, newest `opened_at` first. */
export const openIssues = (records: EngagementRecord[]): IssueRef[] => issuesOf(records).filter((r) => isOpen(r.issue)).sort(byDate((r) => r.issue.opened_at));
