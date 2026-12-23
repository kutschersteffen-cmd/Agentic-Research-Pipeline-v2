import type { ProjectParts } from "../projectParts";
import { GreenBondsNotice, GreenBondsOverview } from "./Overview";
import { GreenBondsResults } from "./Results";
import { BondsPart, ReportDuePart } from "./SetupParts";

/** What Green Bonds adds to the pages every project shares. */
export const greenBonds: ProjectParts = {
  setup: [
    { title: "Bonds", what: "Which bonds to follow", Part: BondsPart },
    { title: "Report due", what: "When a missing report shows up", Part: ReportDuePart },
  ],
  Notice: GreenBondsNotice,
  Overview: GreenBondsOverview,
  Results: GreenBondsResults,
};
