import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { needsOther, type Me } from "../../../lib/reviewKeys";

// Engagement case studies (spec engagement-case-studies, slice 3): what the routes return, what a person may do with it,
// and the calls the screen makes.

export type Part = "theme" | "reason" | "goal" | "result" | "next_step";
export const LIMITS: Record<Part, number> = { theme: 80, reason: 600, goal: 600, result: 600, next_step: 300 };
export type Format = "pptx" | "docx" | "pdf";
export const FORMATS: [Format, string][] = [["pptx", "PowerPoint"], ["docx", "Word"], ["pdf", "PDF"]];
const MAX_COLLECTION = 50;

export interface Problem { code: string; part: string; value: string }
interface Side { year: number; value: number | null; unit: string | null; source: string }
export interface Figure { field_id: string; basis: string; from: Side; to: Side; change: string }
export interface Content {
  header: { company: string; sector: string | null; theme: string; pillars: string[]; period: string; status: string };
  reason: string; goal: string; result: string; next_step: string;
  timeline: { date: string; text: string }[]; timeline_more: string | null; figure: Figure | null;
}
interface Released { content: Content; content_sha256: string; by: string; at: string; record_changed: boolean }
interface Slot { content: Content; content_sha256: string; problems: Problem[]; released: Released | null }
export interface CaseStudyState {
  company_id: string; issue_id: string; version: number; linked: boolean; authors: string[]; overridden: string[];
  named: Slot; anonymous: Slot;
}
export interface CaseStudyRow {
  company_id: string; issue_id: string; company: string; theme: string; period: string; problems: number;
  released: { named: boolean; anonymous: boolean };
}

export const caseStudyKeys = {
  list: ["stewardiq", "case-studies"] as const,
  one: (companyId: string, issueId: string) => ["stewardiq", "case-studies", companyId, issueId] as const,
};

const at = (company_id: string, issue_id: string) => ({ params: { path: { company_id, issue_id } } });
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
  edit: async (c: string, i: string, body: { version: number; texts?: Partial<Record<Part, string | null>>; figure?: FigureChoice | null }) => {
    const r = await typedApi.PUT("/api/stewardship/case-studies/{company_id}/{issue_id}", { ...at(c, i), body });
    if (r.response.status === 409 && r.error && typeof r.error === "object" && "named" in r.error) throw new Changed(r.error as unknown as CaseStudyState);
    return unwrap(r) as unknown as CaseStudyState;
  },
  release: (c: string, i: string, body: { content_sha256: string; anonymous: boolean; identity_checked: boolean }) =>
    typedApi.POST("/api/stewardship/case-studies/{company_id}/{issue_id}/release", { ...at(c, i), body }).then((r) => unwrap(r) as unknown as CaseStudyState),
  withdraw: (c: string, i: string, anonymous: boolean) =>
    typedApi.POST("/api/stewardship/case-studies/{company_id}/{issue_id}/withdraw", { ...at(c, i), body: { anonymous } }).then((r) => unwrap(r) as unknown as CaseStudyState),
  file: (c: string, i: string, format: Format, anonymous: boolean) =>
    downloadFile(`${API_BASE}${base}/${encodeURIComponent(c)}/${encodeURIComponent(i)}/file?format=${format}&anonymous=${anonymous}`, `case-study.${format}`),
  collection: (rows: { issue_id: string }[], anonymous: boolean, format: Format) =>
    downloadFile(`${API_BASE}${base}/collection`, `case-studies.${format}`, { items: rows.map((r) => ({ issue_id: r.issue_id, anonymous })), format }),
};

export const pagePath = (companyId: string, issueId: string) => `#/engagements/case-studies/${encodeURIComponent(companyId)}/${encodeURIComponent(issueId)}`;

const PROBLEM_TEXT: Record<string, string> = {
  gap: "is empty", too_long: "is too long", number: "has a number that is not in the record", phrase: "uses a phrase that is not allowed",
  person: "names a person", figure: "has a figure problem", simulated: "is simulated data", restricted: "is for a restricted company", name: "still names the company",
};
const PART_LABEL: Record<string, string> = {
  theme: "Theme", reason: "Reason", goal: "Goal", result: "Result", next_step: "Next step", figure: "Before and after", issue: "The case study", timeline: "Timeline",
};
export const problemLine = (p: Problem) => `${PART_LABEL[p.part] ?? p.part} ${PROBLEM_TEXT[p.code] ?? p.code}${p.value && p.code !== "gap" ? `: ${p.value}` : ""}`;

const some = (names: string[]) => (names.length <= 3 ? names.join(", ") : `${names.slice(0, 3).join(", ")} and ${names.length - 3} more`);

/** Why "Download collection" is off, or null when it is on: every ticked case study needs the chosen version released. */
export function collectionBlock(rows: CaseStudyRow[], ticked: ReadonlySet<string>, anonymous: boolean): string | null {
  const chosen = rows.filter((r) => ticked.has(r.issue_id));
  if (chosen.length === 0) return "Tick at least one case study.";
  if (chosen.length > MAX_COLLECTION) return `A collection holds at most ${MAX_COLLECTION} case studies.`;
  const missing = chosen.filter((r) => !r.released[anonymous ? "anonymous" : "named"]).map((r) => r.company);
  return missing.length ? `No ${anonymous ? "anonymous" : "named"} version released: ${some(missing)}.` : null;
}

/** Why "Release" is not offered, or null when it is: an approver, who wrote no part of it, and nothing left to fix. */
export function releaseBlock(me: Me | null, authors: string[], problems: Problem[]): string | null {
  if (me?.role !== "approver") return "Only an approver can release a case study.";
  if (needsOther(me, authors)) return "You wrote part of this case study, so another approver has to release it.";
  return problems.length ? "Fix the problems before you release it." : null;
}

export const isEditor = (me: Me | null) => me != null && me.role !== "viewer";
