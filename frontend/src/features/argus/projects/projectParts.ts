import type { ComponentType } from "react";
import type { Project, ProjectSummary } from "../../../types";
import { EsgOverview } from "./esg/EsgOverview";
import { AddedResults, EsgResults } from "./esg/EsgResults";
import { PriorYearsPart } from "./esg/PriorYearsPart";
import { greenBonds } from "./green-bonds";
import { ProxyCorrections } from "./proxy/ProxyCorrections";
import { ProxyOverview } from "./proxy/ProxyOverview";
import { ProxyResults } from "./proxy/ProxyResults";
import { ProxyReview } from "./proxy/ProxyReview";
import { GuidelinesPart, ProviderPart } from "./proxy/ProxySetup";
import type { SetupDraft } from "./setupDraft";
import { ThemesOverview } from "./themes/ThemesOverview";
import { ThemesResults } from "./themes/ThemesResults";
import { ThemesSetup } from "./themes/ThemesSetup";

/** What one project shows beyond the pages every project shares. A part left out keeps the shared page. */
export interface ProjectParts {
  /** Sections of its own on Setup, after Schema. Their edits go through `draft.editOwn`, their values come from `draft.own`. */
  setup?: { title: string; what: string; Part: ComponentType<{ draft: SetupDraft; disabled: boolean }> }[];
  /** Above `Get started`, while the project has no values. */
  Notice?: ComponentType<{ project: Project }>;
  /** In place of the shared overview, once the project has values. */
  Overview?: ComponentType<{ project: Project; summary: ProjectSummary; search: string }>;
  /** Shows `Overview` from the start, in place of `Get started`: for a project with something to show before its first value. */
  overviewFirst?: true;
  /** In place of the shared review. */
  Review?: ComponentType<{ project: Project; page: string | undefined; search: string }>;
  /** Below the shared calibration page, whatever that page shows. */
  Calibration?: ComponentType<{ project: Project }>;
  /** In place of the shared results; it also answers the addresses below `results/` except `results/handover`. */
  Results?: ComponentType<{ project: Project; page: string | undefined; search: string }>;
}

/** By project id, for the four projects ARP brings. */
const PROJECT_PARTS: Record<string, ProjectParts> = {
  themes: {
    Overview: ThemesOverview, overviewFirst: true, Results: ThemesResults,
    setup: [{ title: "Themes", what: "What Results shows per company", Part: ThemesSetup }],
  },
  esg: { setup: [{ title: "Comparison", what: "What Results compares with", Part: PriorYearsPart }], Overview: EsgOverview, Results: EsgResults },
  "green-bonds": greenBonds,
  "proxy-usa": {
    setup: [
      { title: "Guidelines", what: "Which policy gives the recommendation", Part: GuidelinesPart },
      { title: "Voting provider", what: "For comparison only", Part: ProviderPart },
    ],
    Overview: ProxyOverview, overviewFirst: true, Review: ProxyReview, Results: ProxyResults, Calibration: ProxyCorrections,
  },
};
/** For a project a person added. */
const ADDED: ProjectParts = { Overview: EsgOverview, Results: AddedResults };

export const partsOf = (projectId: string): ProjectParts => PROJECT_PARTS[projectId] ?? ADDED;
