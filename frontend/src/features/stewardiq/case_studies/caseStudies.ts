import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { needsOther, type Me } from "../../../lib/reviewKeys";
import type { S } from "../../../types";
import { dayMonth } from "../../../lib/issuer360";
import { eventText, type Row as Engagement } from "../desk/engagements";
import { storing } from "../../../lib/storing";

// Engagement case studies (specs engagement-case-studies, slice 3, and engagement-desk, slice 7): what the routes return, what a person may do with it,
// and the calls the screen makes.

export type Part = "theme" | "reason" | "goal" | "result" | "next_step";
export const LIMITS: Record<Part, number> = { theme: 80, reason: 600, goal: 600, result: 600, next_step: 300 };
export type Format = "pptx" | "docx" | "pdf";
export const FORMATS: [Format, string][] = [["pptx", "PowerPoint"], ["docx", "Word"], ["pdf", "PDF"]];
export type Naming = S["Naming"]["naming"];
const MAX_COLLECTION = 50;

export interface Problem { code: string; part: string; value: string }
interface Side { year: number; value: number | null; unit: string | null; source: string }
export interface Figure { field_id: string; basis: string; from: Side; to: Side; change: string }
/** `detail` is there for a contact only: the first sentence of its summary. */
export interface Entry { date: string; text: string; detail?: string | null }
export interface Content {
  header: { company: string; sector: string | null; theme: string; pillars: string[]; period: string; status: string };
  reason: string; goal: string; result: string; next_step: string;
  timeline: Entry[]; timeline_more: string | null; figure: Figure | null;
}
interface Released { content: Content; content_sha256: string; by: string; at: string; record_changed: boolean }
interface Slot { content: Content; content_sha256: string; problems: Problem[]; released: Released | null }
export type StoredVersion = S["CaseStudyVersion"] & { named: Content; anonymous: Content };
export interface CaseStudyState {
  company_id: string; issue_id: string; version: number; linked: boolean; authors: string[]; overridden: string[];
  naming: Naming;
  /** The parts a person wrote whose record changed since, each with the day it was written before. */
  outdated: Partial<Record<Part, string>>;
  named: Slot; anonymous: Slot;
}
export interface CaseStudyRow {
  company_id: string; issue_id: string; company: string; naming: Naming; version: number; updated: string;
  released: { named: boolean; anonymous: boolean };
}
export type ListedCaseStudy = CaseStudyRow & { engagement: Engagement };

export const caseStudyKeys = {
  list: ["stewardiq", "case-studies"] as const,
  one: (companyId: string, issueId: string) => ["stewardiq", "case-studies", companyId, issueId] as const,
  versions: (issueId: string) => ["stewardiq", "case-studies", "versions", issueId] as const,
  version: (issueId: string, version: number) => ["stewardiq", "case-studies", "versions", issueId, version] as const,
};

const at = (company_id: string, issue_id: string) => ({ params: { path: { company_id, issue_id } } });
const of = (engagement_id: string) => ({ params: { path: { engagement_id } } });
const base = "/api/stewardship/case-studies";

/** What the server said to a save of an old version: the current state, to show instead. */
export class Changed extends Error {
  state: CaseStudyState;
  constructor(state: CaseStudyState) {
    super("The case study was changed meanwhile. The current text is shown.");
    this.state = state;
  }
}

export interface FigureChoice { field_id: string; basis: string; year_from: number; year_to: number }

export const caseStudyApi = {
  list: () => typedApi.GET("/api/stewardship/case-studies").then((r) => unwrap(r) as unknown as CaseStudyRow[]),
  get: (c: string, i: string) =>
    typedApi.GET("/api/stewardship/case-studies/{company_id}/{issue_id}", at(c, i)).then((r) => unwrap(r) as unknown as CaseStudyState),
  edit: (c: string, i: string, body: { version: number; texts?: Partial<Record<Part, string | null>>; figure?: FigureChoice | null }) => storing(async () => {
    const r = await typedApi.PUT("/api/stewardship/case-studies/{company_id}/{issue_id}", { ...at(c, i), body });
    if (r.response.status === 409 && r.error && typeof r.error === "object" && "named" in r.error) throw new Changed(r.error as unknown as CaseStudyState);
    return unwrap(r) as unknown as CaseStudyState;
  }),
  release: (c: string, i: string, body: { content_sha256: string; anonymous: boolean; identity_checked: boolean }) =>
    storing(() => typedApi.POST("/api/stewardship/case-studies/{company_id}/{issue_id}/release", { ...at(c, i), body }).then((r) => unwrap(r) as unknown as CaseStudyState)),
  withdraw: (c: string, i: string, anonymous: boolean) =>
    storing(() => typedApi.POST("/api/stewardship/case-studies/{company_id}/{issue_id}/withdraw", { ...at(c, i), body: { anonymous } }).then((r) => unwrap(r) as unknown as CaseStudyState)),
  file: (c: string, i: string, format: Format, anonymous: boolean) =>
    downloadFile(`${API_BASE}${base}/${encodeURIComponent(c)}/${encodeURIComponent(i)}/file?format=${format}&anonymous=${anonymous}`, `case-study.${format}`),
  versions: async (i: string) => unwrap(await typedApi.GET("/api/engagement/desk/case-studies/{engagement_id}/versions", of(i))),
  version: async (engagement_id: string, version: number) =>
    unwrap(await typedApi.GET("/api/engagement/desk/case-studies/{engagement_id}/versions/{version}", { params: { path: { engagement_id, version } } })) as unknown as StoredVersion,
  naming: (i: string, naming: Naming) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/case-studies/{engagement_id}/naming", { ...of(i), body: { naming } })).naming),
  collection: (items: CollectionItem[], format: Format) =>
    downloadFile(`${API_BASE}${base}/collection`, `case-studies.${format}`, { items: items.map(({ issue_id, anonymous }) => ({ issue_id, anonymous })), format }),
};

export const pagePath = (companyId: string, issueId: string) => `#/stewardiq/reports/case-studies/${encodeURIComponent(companyId)}/${encodeURIComponent(issueId)}`;

const PROBLEM_TEXT: Record<string, string> = {
  gap: "is empty", too_long: "is too long", number: "has a number that is not in the record", phrase: "uses a phrase that is not allowed",
  person: "names a person", figure: "has a figure problem", simulated: "is simulated data", restricted: "is for a restricted company", name: "still names the company",
};
const PART_LABEL: Record<string, string> = {
  theme: "Theme", reason: "Reason", goal: "Goal", result: "Result", next_step: "Next step", figure: "Before and after", issue: "The case study", timeline: "Timeline",
};
export const problemLine = (p: Problem) => `${PART_LABEL[p.part] ?? p.part} ${PROBLEM_TEXT[p.code] ?? p.code}${p.value && p.code !== "gap" ? `: ${p.value}` : ""}`;

const some = (names: string[]) => (names.length <= 3 ? names.join(", ") : `${names.slice(0, 3).join(", ")} and ${names.length - 3} more`);

/** The case studies with their engagements, the one updated last on top. */
export function newestFirst(studies: CaseStudyRow[], engagements: Engagement[]): ListedCaseStudy[] {
  const byId = new Map(engagements.map((e) => [e.engagement_id, e]));
  return studies.flatMap((s) => { const engagement = byId.get(s.issue_id); return engagement ? [{ ...s, company: engagement.company, engagement }] : []; })
    .sort((a, b) => b.updated.localeCompare(a.updated) || a.company.localeCompare(b.company));
}

/** The `Released` column: the versions a second person released. */
export const releasedText = ({ released }: Pick<CaseStudyRow, "released">): string =>
  [released.named && "With name", released.anonymous && "Without name"].filter(Boolean).join(", ") || "Not released";

export interface CollectionItem { issue_id: string; company: string; anonymous: boolean; released: boolean }

/** What the download holds: the ticked ones, else every released one. A company is named only where the case study allows it. */
export function collectionOf(rows: CaseStudyRow[], ticked: CaseStudyRow[], withoutNames: boolean): CollectionItem[] {
  const items = (ticked.length ? ticked : rows).map((r) => {
    const anonymous = withoutNames || r.naming === "anonymous";
    return { issue_id: r.issue_id, company: r.company, anonymous, released: r.released[anonymous ? "anonymous" : "named"] };
  });
  return ticked.length ? items : items.filter((i) => i.released);
}

/** Why the download is off, or null when it is on: every ticked case study needs its version released. */
export function collectionBlock(items: CollectionItem[], isTicked: boolean): string | null {
  if (items.length === 0) return "Nothing is released yet.";
  if (items.length > MAX_COLLECTION) return `A collection holds at most ${MAX_COLLECTION} case studies. Tick the ones you need.`;
  const missing = isTicked ? items.filter((i) => !i.released).map((i) => `${i.company} (${i.anonymous ? "without name" : "with name"})`) : [];
  return missing.length ? `Not released yet: ${some(missing)}.` : null;
}

/** The entries of the last contact: everything on the day of the newest one. */
export function isOfLastContact(timeline: Entry[], entry: Entry): boolean {
  const last = timeline.filter((e) => typeof e.detail === "string").at(-1);
  return last !== undefined && entry.date === last.date && entry.text !== "Opened";
}

/** The line under the company: `Ongoing since 1 Feb 2026`, `Closed, 3 Feb 2025 to 4 May 2026`. */
export const periodText = ({ status, period }: Pick<Content["header"], "status" | "period">): string =>
  eventText(period.endsWith(" to ongoing") ? `${status} since ${period.replace(" to ongoing", "")}` : `${status}, ${period}`);

export const day = (date: string): string => (date ? dayMonth(date) : "No date");

/** Why "Release" is not offered, or null when it is: an approver, who wrote no part of it, and nothing left to fix. */
export function releaseBlock(me: Me | null, authors: string[], problems: Problem[]): string | null {
  if (me?.role !== "approver") return "Only an approver can release a case study.";
  if (needsOther(me, authors)) return "You wrote part of this case study, so another approver has to release it.";
  return problems.length ? "Fix the problems before you release it." : null;
}

export const isEditor = (me: Me | null) => me != null && me.role !== "viewer";
