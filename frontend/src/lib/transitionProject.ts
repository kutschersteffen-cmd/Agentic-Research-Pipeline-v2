/** Active Transition Intel topic pack (project) and 4-stage workflow URL helpers
 * (spec transition-intel-4stage-flow §1 & Decision 3). */
import { typedApi, unwrap } from "../api/typedClient";
import { PROJECT } from "./transitionWorkbench";

export interface TransitionProject {
  project_id: string;
  name: string;
  theme: string;
  created_by?: string | null;
}

export const FALLBACK_PROJECTS: TransitionProject[] = [
  { project_id: PROJECT, name: "Climate Transition (ACT / IEA)", theme: PROJECT },
];

export type WorkflowStageId = "portfolio" | "barriers" | "scoring" | "pack";

export const WORKFLOW_STAGES: readonly { id: WorkflowStageId; label: string; path: string }[] = [
  { id: "portfolio", label: "1. Portfolio & Verdicts", path: "/transition/plans" },
  { id: "barriers", label: "2. Barriers & Pathways", path: "/transition/pathways" },
  { id: "scoring", label: "3. Scoring Studio", path: "/transition/scorecard" },
  { id: "pack", label: "4. Topic Pack & Argus", path: "/transition/indicators" },
];

/** Map a `#/transition/<screen>` segment to its workflow stage, or null on an unknown screen. */
export function activeStageOf(screen: string): WorkflowStageId | null {
  if (screen === "plans" || screen === "company" || screen === "assessments" || screen === "evidence") return "portfolio";
  if (screen === "pathways") return "barriers";
  if (screen === "scorecard") return "scoring";
  if (screen === "indicators" || screen === "schemas") return "pack";
  return null;
}

/** Read `?project=<id>` from a router search string; defaults to `climate_transition`. */
export function activeProject(search: string): string {
  const id = new URLSearchParams(search).get("project")?.trim();
  return id || PROJECT;
}

/** Build a `#/...` or `/...` URL preserving `?project=<id>` when non-default (omitted for `climate_transition`). */
export function withProject(href: string, projectId: string): string {
  const [base, query = ""] = href.split("?");
  const params = new URLSearchParams(query);
  if (projectId && projectId !== PROJECT) params.set("project", projectId);
  else params.delete("project");
  const qs = params.toString();
  return qs ? `${base}?${qs}` : base;
}

/** Fetch Transition Intel projects (topic packs); falls back to the flagship climate pack on error or empty list. */
export async function listTransitionProjects(): Promise<TransitionProject[]> {
  try {
    const res = await typedApi.GET("/api/transition-projects");
    const rows = unwrap(res) as unknown as TransitionProject[];
    return Array.isArray(rows) && rows.length > 0 ? rows : FALLBACK_PROJECTS;
  } catch {
    return FALLBACK_PROJECTS;
  }
}
