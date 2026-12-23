import type { S } from "../../../../types";
import { plural } from "../figures/content.ts";

/** What the reports of the desk (spec engagement-desk, slice 8) are called and what their figures say. Nothing here reads or draws. */

export type Report = S["DeskReport"];
export type Line = S["ReportLine"];
export type Kind = Line["kind"];
export type Format = "docx" | "pdf" | "xlsx";

export const REPORTS = "#/stewardiq/reports/reports";
export const reportPath = (id: string) => `${REPORTS}/${encodeURIComponent(id)}`;
export const newReportPath = (year: number, kind?: Kind) => `${REPORTS}/new?year=${year}${kind ? `&kind=${kind}` : ""}`;

export const KINDS: Record<Kind, string> = { client: "Client report", uk_code: "UK Stewardship Code", icswg: "ICSWG questionnaire", annual: "Annual stewardship report" };
export const KIND_NOTES: Record<Kind, string> = {
  client: "Engagements with the companies in the client's portfolios", uk_code: "The six principles; engagement is filled from the record",
  icswg: "Excel with the figures and three case studies", annual: "Public; names a company only where its case study allows it",
};
/** Written every year; a client report only for a client who wants one. */
export const YEARLY: Kind[] = ["uk_code", "icswg", "annual"];

export const pointsOpen = (n: number) => `${plural(n, "point")} open`;
export const stateText = (r: Pick<Line, "state" | "open_points">): string =>
  r.state === "approved" ? "Approved" : r.state === "in_review" ? "Being read" : r.open_points ? pointsOpen(r.open_points) : "Draft";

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
