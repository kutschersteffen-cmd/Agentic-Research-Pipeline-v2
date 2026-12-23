import type { ComponentType } from "react";
import type { Project, ProjectSummary } from "../../../types";
import type { SetupDraft } from "./setupDraft";

/** What one project shows beyond the pages every project shares. A part left out keeps the shared page. */
export interface ProjectParts {
  /** A section of its own on Setup, after Schema. Its edits go through `draft.editOwn`, its values come from `draft.own`. */
  setup?: { title: string; what: string; Part: ComponentType<{ draft: SetupDraft; disabled: boolean }> };
  /** Above `Get started`, while the project has no values. */
  Notice?: ComponentType<{ project: Project }>;
  /** In place of the shared overview, once the project has values. */
  Overview?: ComponentType<{ project: Project; summary: ProjectSummary }>;
  /** In place of the shared results; it also answers the addresses below `results/` except `results/handover`. */
  Results?: ComponentType<{ project: Project; page: string | undefined; search: string }>;
}

/** By project id, for the four projects ARP brings. */
const PROJECT_PARTS: Record<string, ProjectParts> = {};
/** For a project a person added. */
const ADDED: ProjectParts = {};

export const partsOf = (projectId: string): ProjectParts => PROJECT_PARTS[projectId] ?? ADDED;
