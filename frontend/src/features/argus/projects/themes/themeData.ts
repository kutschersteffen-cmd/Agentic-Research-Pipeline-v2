import { useMutation, useQueryClient } from "@tanstack/react-query";
import { cellText } from "../../../../lib/argusLedger";
import { projectApi, projectHref, putProject } from "../../../../lib/argusProjects";
import type { Project, ProjectMatrix, ProjectTheme } from "../../../../types";

export type ThemeCompany = ProjectTheme["companies"][number];
export type Cell = ProjectMatrix["cells"][number];

const RATINGS = ["High", "Medium", "Low"];

/** The project's page of one theme: on the overview while it waits, in Results once it is taken. */
export const themeHref = (project: Project, theme: ProjectTheme) => `${projectHref(project.project_id, theme.taken ? "results" : "")}?theme=${encodeURIComponent(theme.id)}`;
export const companyHref = (project: Project, theme: ProjectTheme, companyId: string) =>
  `${projectHref(project.project_id, "results/company")}?${new URLSearchParams({ theme: theme.id, company: companyId })}`;

export const taxonomyOf = (theme: ProjectTheme) => theme.id.slice(0, theme.id.lastIndexOf(":"));
/** The version of a theme that is taken while `waiting` waits. */
export const takenVersion = (themes: ProjectTheme[], waiting: ProjectTheme) => themes.find((t) => t.taken && taxonomyOf(t) === taxonomyOf(waiting));

export const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
export const ratingCounts = (theme: ProjectTheme) => RATINGS.map((r) => theme.companies.filter((c) => c.rating === r).length);
export const openValues = (theme: ProjectTheme) => theme.companies.reduce((sum, c) => sum + c.open, 0);

/** Whether a rating was made more than the project's `evidence_months` ago. */
export function tooOld(company: ThemeCompany, project: Project, now = new Date()): boolean {
  const oldest = new Date(now);
  oldest.setMonth(oldest.getMonth() - project.setup.evidence_months);
  return new Date(company.rated_at) < oldest;
}

/** The chosen field's values: up to three years that have one, oldest first, and the cell of a company in a year. The last is the
 * year the project's results stand at, so one early report or a target for 2030 does not hide the others. */
export function revenueShares(theme: ProjectTheme, matrix: ProjectMatrix | undefined) {
  const companies = new Set(theme.companies.map((c) => c.company_id));
  const cells = (matrix?.cells ?? []).filter((c) => c.field_id === theme.revenue_share?.field_id && companies.has(c.company_id) && typeof c.value === "number");
  const held = [...new Set(cells.map((c) => c.year))].sort((a, b) => b - a);
  const past = held.filter((y) => y <= (matrix?.default_year ?? Infinity));
  const years = (past.length ? past : held).slice(0, 3).reverse();
  const of = (companyId: string, year: number | undefined) => cells.find((c) => c.company_id === companyId && c.year === year);
  // A share is drawn against the whole; a field in another unit against its largest value.
  const whole = theme.revenue_share?.unit === "%" ? 100 : Math.max(0, ...cells.map((c) => Number(c.value)));
  return { years, of, whole };
}

export const valueText = (cell: Pick<Cell, "value" | "unit">) => `${cellText(cell.value, cell.unit)}${cell.unit ? ` ${cell.unit}` : ""}`;
export const width = (cell: Cell | undefined, whole: number) => (cell && whole > 0 ? Math.min(100, Math.max(0, (100 * Number(cell.value)) / whole)) : 0);

/** Taking a theme that waits, or leaving it: both answer with the project as it is then. */
export function useThemeDecision(project: Project, theme: ProjectTheme) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (take: boolean) => (take ? projectApi.takeTheme : projectApi.dropTheme)(project.project_id, theme.id),
    onSuccess: (next) => { putProject(queryClient, next); window.location.hash = projectHref(project.project_id); },
  });
}
