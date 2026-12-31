import { EXPOSURE } from "../theme-builder/RatingCells";
import type { CompanyRating } from "../theme-builder/themeApi";

/** The three choices above the list of Review (spec theme-lab-three-pages, slice 4). */
export type Show = "needs" | "companies" | "values" | "all";

/** A decision that is open, a level that is unclear, or a company that belongs to the theme without a level: a person has to decide. */
export const needsYou = (r: CompanyRating) => r.decision === "open" || r.rating === "Unclear" || (r.decision === "belongs" && r.rating === "None");

/** Companies the run flagged, decided or not: everything a person has touched or still has to touch. */
const isCompany = (r: CompanyRating) => r.decision != null || r.correction != null || r.rating === "Unclear";

export const SHOWS: [Show, string, (r: CompanyRating) => boolean][] = [
  ["needs", "Needs you", needsYou], ["companies", "Companies", isCompany], ["values", "Values", () => false], ["all", "All", () => true],
];

/** The level ARP proposes: a company a person left out has the level None, but ARP proposed another. */
export const levelOf = (r: CompanyRating): CompanyRating["rating"] => (r.rating === "None" && r.proposed && r.proposed !== "None" ? r.proposed : r.rating);

/** Whether the confidence of a row means something: no model read a company that has no level, and ARP has no level to be sure of. */
export const hasConfidence = (r: CompanyRating) => !r.not_read && levelOf(r) !== "None";

/** What ARP proposes for the company, in the words of the list: "In the theme, minor", "Unclear" or "No level yet". */
export function proposal(r: CompanyRating): string {
  const level = levelOf(r);
  if (level === "Unclear") return "Unclear";
  if (level === "None") return "No level yet";
  return `In the theme, ${EXPOSURE[level].toLowerCase()}`;
}

/** What a person decided on a company, in the words of the table of Review. */
export function decisionWord(r: CompanyRating): string | null {
  if (r.decision === "left_out" || (r.correction != null && r.rating === "None")) return "Rejected";
  if (r.correction != null) return "Overridden";
  if (r.decision === "belongs") return "Approved";
  return r.decision === "open" ? "Awaiting review" : null;
}

/** Approve needs a level: an unclear or missing level is chosen with Override. */
export const hasLevel = (r: CompanyRating) => levelOf(r) !== "Unclear" && levelOf(r) !== "None";
/** Approve answers a company the run flagged, or approves the clear result of one nobody decided; a row a person corrected or the review keeps has their word already. */
export const canApprove = (r: CompanyRating) => hasLevel(r) && (r.decision != null || (r.correction == null && !r.kept));
export const NO_LEVEL = "ARP has no level for it. Choose one with Override.";

/** The row to go to after `id` was decided: the next one that needs you, else the first one that does; none if `id` was the last. */
export function nextOpen(rows: CompanyRating[], id: string): string | undefined {
  const open = rows.filter((r) => needsYou(r) && r.company_id !== id);
  const at = rows.findIndex((r) => r.company_id === id);
  return (open.find((r) => rows.indexOf(r) > at) ?? open[0])?.company_id;
}

/** The row before or after `id` in what is shown; the ends stay where they are. */
export function neighbour(rows: Pick<CompanyRating, "company_id">[], id: string | undefined, step: 1 | -1): string | undefined {
  if (rows.length === 0) return undefined;
  const at = rows.findIndex((r) => r.company_id === id);
  return rows[Math.min(rows.length - 1, Math.max(0, at < 0 ? 0 : at + step))].company_id;
}

/** How the decisions of the person stand: approved, overridden with another level, rejected. */
export function tally(rows: CompanyRating[]) {
  const decided = rows.filter((r) => r.decision != null || r.correction != null);
  const rejected = decided.filter((r) => r.decision === "left_out" || (r.correction != null && r.rating === "None"));
  const overridden = decided.filter((r) => !rejected.includes(r) && r.correction != null);
  return { approved: decided.length - rejected.length - overridden.length, overridden: overridden.length, rejected: rejected.length };
}

export const GROUP_NAMES = { in_theme: "In the theme", no_link: "Read, no link to the theme", not_found: "Not found by the search" } as const;
export const GROUP_TEXTS = {
  in_theme: "The model found a level and was sure.",
  no_link: "The model read the report and found no link to the theme.",
  not_found: "No search way found it, so no model read it.",
} as const;
