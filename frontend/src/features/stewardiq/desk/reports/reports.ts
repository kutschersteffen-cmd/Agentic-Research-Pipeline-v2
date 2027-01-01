import type { S } from "../../../../types";
import { plural } from "../figures/content.ts";

/** What the reports of the desk (spec engagement-desk, slice 8) are called and what their figures say. Nothing here reads or draws. */

export type Report = S["DeskReport"];
export type Line = S["ReportLine"];
export type Kind = Line["kind"];
export type Format = "docx" | "pdf" | "pptx" | "xlsx";

export const REPORTS = "#/stewardiq/reports/reports";
export const reportPath = (id: string) => `${REPORTS}/${encodeURIComponent(id)}`;
export const newReportPath = (year: number, kind?: Kind) => `${REPORTS}/new?year=${year}${kind ? `&kind=${kind}` : ""}`;

export const KINDS: Record<Kind, string> = { voice: "VOICE influence report", client: "Client report", uk_code: "UK Stewardship Code", icswg: "ICSWG questionnaire", annual: "Annual stewardship report" };
export const KIND_NOTES: Record<Kind, string> = {
  voice: "For a client: levels and classes of the goals closed in the year",
  client: "Engagements with the companies in the client's portfolios", uk_code: "One document from A to Principle 6; keeps what has not changed since the last one",
  icswg: "Excel with the figures and three case studies", annual: "Public; names a company only where its case study allows it",
};
/** These say which companies are held: they need portfolios and access to holdings. */
export const FOR_CLIENTS: Kind[] = ["voice", "client"];
/** The files of a kind, the first one chosen. */
export const formatsOf = (kind: Kind): Partial<Record<Format, string>> =>
  kind === "icswg" ? { xlsx: "Excel" } : kind === "voice" ? { pdf: "PDF", pptx: "PowerPoint", xlsx: "Excel" } : { pdf: "PDF", docx: "Word" };
/** Written every year; a client report only for a client who wants one. */
export const YEARLY: Kind[] = ["uk_code", "icswg", "annual"];

export const pointsOpen = (n: number) => `${plural(n, "point")} open`;
export const stateText = (r: Pick<Line, "state" | "open_points"> & { signed?: Line["signed"] }): string =>
  r.state === "approved" ? (r.signed ? "Signed" : r.signed === false ? "Approved, not signed" : "Approved") : r.state === "in_review" ? "Being read" : r.open_points ? pointsOpen(r.open_points) : "Draft";

const PILLARS = { E: "Environment", S: "Social", G: "Governance", none: "Without a pillar" };
export type Figures = S["ReportFigures"];
/** The figures as the files show them: 0 is written as 0, a share of nothing as `Not recorded`. */
export function figureRows(f: Figures): [name: string, value: string][] {
  const { n, of, pct } = f.with_goal_and_contacts;
  const pillars = Object.entries(PILLARS).map(([id, name]) => `${name} ${f.by_pillar[id] ?? 0}`);
  return [
    ["Companies engaged", String(f.entities)], ["Engagements", String(f.engagements)], ["By pillar", pillars.join(", ")],
    ["With a goal and more than one contact", pct === null ? "Not recorded" : `${n} of ${of}, ${pct} %`],
    ...Object.entries(f.steps).map(([step, count]): [string, string] => [`Reached: ${step}`, String(count)]),
    ["Escalated", String(f.escalated)], ["Goals reached", String(f.goals_reached)],
  ];
}

type ClosedGoal = S["VoiceReport"]["goals"][number];
export const VOICE_CRITERIA = { request: "Request", follow_up: "Follow-up", outcome: "Outcome", clues: "Clues", obstacle: "Obstacle", recognised: "Recognised" } as const satisfies Record<keyof ClosedGoal["criteria"], string>;
export const VOICE_ROLES: Record<ClosedGoal["role"], string> = { bilateral: "Bilateral", lead: "Lead", active: "Active support", passive: "Passive support" };
const CLASSES = ["Transformation", "Contributory", "Signal", "No influence"];
const TYPES = ["Transparency", "Operational", "Strategic", "No type"];
/** The closed goals per class and goal type, with the totals, as the files show them. */
export function classCounts(goals: Pick<ClosedGoal, "voice_class" | "goal_type">[]): { columns: string[]; rows: (string | number)[][] } {
  if (goals.length === 0) return { columns: [], rows: [] };
  const line = (name: string, those: typeof goals) => [name, ...TYPES.map((t) => those.filter((g) => (g.goal_type ?? "No type") === t).length), those.length];
  const classOf = (g: typeof goals[number]) => (g.voice_class && CLASSES.includes(g.voice_class) ? g.voice_class : "No class");
  return { columns: ["Class", ...TYPES, "Total"], rows: [...[...CLASSES, "No class"].map((name) => line(name, goals.filter((g) => classOf(g) === name))), line("All", goals)] };
}

export type Code = NonNullable<Report["code"]>;
export type CodePart = Code["parts"][number];
export const RHYTHMS: Record<CodePart["rhythm"], string> = { yearly: "Every year", on_change: "Only on change" };
/** Where the text of a part stands: against the last report, or as a draft by ARP. */
export function partState(part: CodePart, text: string, fromRecord: boolean): string | null {
  if (!text || fromRecord) return null;
  if (part.unchecked) return "New, please check";
  if (part.sources.length) return "Checked";
  if (!part.last) return null;
  return part.kept ? `Kept from ${part.last.source}` : "Changed";
}
export type ReportDocument = S["ReportDocumentLine"];
export type DocumentKind = NonNullable<ReportDocument["kind"]>;
export const DOCUMENT_KINDS: Record<DocumentKind, string> = {
  last_report: "Earlier report", statement: "Stewardship statement", policy: "Policy", activity: "Text about an activity", other: "Other",
};
/** What a document most likely is, by its file name; the person decides. */
export function kindOfFile(name: string): DocumentKind {
  const n = name.toLowerCase();
  return /policy|guideline|principles/.test(n) ? "policy" : /statement/.test(n) ? "statement" : /report|uksc|stewardship.?code/.test(n) ? "last_report" : /note|minutes|event|case|activit/.test(n) ? "activity" : "other";
}
const SOURCE_KINDS: Record<CodePart["sources"][number]["kind"], string> = { entry: "Approved answer", document: "Document", figure: "Figure from the record", case_study: "Released case study" };
export const sourceName = (s: CodePart["sources"][number]): string => [SOURCE_KINDS[s.kind], s.place].filter(Boolean).join(", ");

/** `2025 answer` for a report that has its year in the title. */
export const lastName = (source: string): string => `${/\b20\d\d\b/.exec(source)?.[0] ?? "Last"} answer`;

export type Note = S["Note"];
export type NoteKind = Note["kind"];
export const NOTE_KINDS: Record<NoteKind, string> = {
  conflict: "Contradiction", forbidden: "Word to avoid", emco: "EmCo", number: "Number without a source", term: "Another word than in your documents", style: "Sounds like a machine",
};
/** `text` cut at every place of `hits`: the odd pieces are the hits, as they are written there. */
export function splitAtHits(text: string, hits: string[]): string[] {
  if (!hits.length) return [text];
  const words = [...hits].sort((a, b) => b.length - a.length).map((h) => h.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+"));
  return text.split(new RegExp(`(?<![\\p{L}\\p{N}_])(${words.join("|")})(?![\\p{L}\\p{N}_])`, "iu"));
}
