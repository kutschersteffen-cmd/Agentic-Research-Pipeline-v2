import { WORKSPACES, stepHref, workspaceOfRoute, type Workspace, type WorkspaceId } from "./processes.ts";

// What the sidebar shows: the current workspace's groups of screens, and which link is the current one.

type SidebarLink = [href: string, label: string];
export type SidebarGroup = { title: string; links: SidebarLink[] };

/** The order of the workspaces in the sidebar's "Workspaces" list. */
export const SIDEBAR_ORDER: WorkspaceId[] = ["argus", "rdLab", "stewardiq", "transitionIntel", "dataHub"];

/** A workspace's groups: its overview, then one group per process (the screens its steps open), then "More". */
export function sidebarGroups(w: Workspace): SidebarGroup[] {
  const taken = new Set<string>();
  const groups: SidebarGroup[] = [{ title: w.short ?? w.name, links: [[`#/${w.id}`, "Overview"]] }];
  for (const process of w.processes) {
    const links: SidebarLink[] = [];
    for (const step of process.steps) {
      if (step.planned) continue;
      const to = stepHref(step);
      for (const screen of w.screens) {
        if (taken.has(screen[0]) || !(to === screen[0] || to.startsWith(screen[0] + "/"))) continue;
        taken.add(screen[0]);
        links.push(screen);
      }
    }
    if (links.length) groups.push({ title: process.title, links });
  }
  const more = w.screens.filter(([href]) => !taken.has(href));
  if (more.length) groups.push({ title: "More", links: more });
  return groups;
}

/** Argus has fixed groups: its eight core screens, plus Ratings, Settings and Background Agents under Operations. */
export const ARGUS_GROUPS: SidebarGroup[] = [
  {
    title: "Argus View",
    links: [
      ["#/argus", "Overview"],
      ["#/argus/new", "Extraction"],
      ["#/argus/glasbox", "Glasbox"],
      ["#/argus/review", "Review"],
      ["#/argus/docs", "Docs page"],
      ["#/argus/runs", "Run history"],
      ["#/argus/inspector", "Inspector"],
      ["#/argus/desk", "Research Desk"],
    ],
  },
  { title: "Operations", links: [["#/argus/ratings", "Ratings"], ["#/argus/settings", "Settings"], ["#/backgroundAgents", "Background Agents"]] },
];

/** Theme Lab has fixed groups covering its core flows plus Taxonomy Library, Authority Taxonomy, Dossiers and Value Chain. */
export const RD_LAB_GROUPS: SidebarGroup[] = [
  {
    title: "Theme Lab",
    links: [["#/rdLab", "Overview"], ["#/emergingThemes", "Theme Radar"], ["#/rdLab/new", "New theme"], ["#/rdLab/match", "Match companies"]],
  },
  {
    title: "Catalog & analysis",
    links: [
      ["#/taxonomy/catalog", "Taxonomy Library"],
      ["#/taxonomy/authority", "Authority Taxonomy"],
      ["#/themes", "Theme dossiers"],
      ["#/designStrategy", "Thematic Universe"],
      ["#/valueChain", "Value Chain Explorer"],
      ["#/drivers", "Drivers"],
    ],
  },
];

/** Portfolios sub-navigation: the portfolio list plus every Portfolio Risk Monitoring screen. */
export const PORTFOLIO_GROUPS: SidebarGroup[] = [
  {
    title: "Portfolios",
    links: [
      ["#/portfolios", "All portfolios"],
      ["#/portfolio-monitoring/holdings", "Holdings Intake"],
      ["#/portfolio-monitoring/monitoring", "Monitoring Alerts"],
      ["#/portfolio-monitoring/analytics", "Portfolio Analytics"],
      ["#/portfolio-monitoring/emissions", "Financed Emissions"],
      ["#/portfolio-monitoring/profiles", "Company Profiles"],
      ["#/portfolio-monitoring/ask", "Ask the Portfolio"],
    ],
  },
];

/** Notes & reports sub-navigation: Notes & Ask, Presentations & Reports, and RFP Answers. */
export const NOTES_GROUPS: SidebarGroup[] = [
  {
    title: "Notes & reports",
    links: [
      ["#/agent", "Notes & Ask"],
      ["#/agent?mode=presentation", "Presentations & Reports"],
      ["#/agent?mode=rfp", "RFP Answers"],
    ],
  },
];

/** Design Studio has fixed groups too: its stages, with the frameworks on top (no cross-workspace Portfolio redirect). */
export const DESIGN_STUDIO_GROUPS: SidebarGroup[] = [
  { title: "Frameworks", links: [["#/transition/frameworks", "Frameworks"], ["#/transition/frameworks/new", "New framework"]] },
  {
    title: "Schemas",
    links: [["#/definitions/extraction", "Schema Workbench"], ["#/transition/schemas", "Extraction Schemas"], ["#/transition/indicators", "Plan Indicators"]],
  },
  {
    title: "Plans and barriers",
    links: [["#/transition/plans", "Plan assessment"], ["#/transitionBarrier", "Barriers"], ["#/transition/pathways", "Policies & Pathways"], ["#/transition/evidence", "Evidence & Action-Barriers"]],
  },
  { title: "Rules and scoring", links: [["#/transition/scorecard", "Scoring"], ["#/transition/rules", "Rules"], ["#/transition/assessments", "Assessments & Rankings"]] },
];

/** Data Hub has two groups: the data people read, and the reference data behind it (spec research-workbench, slice 9). */
export const DATA_HUB_GROUPS: SidebarGroup[] = [
  { title: "Data", links: [["#/library", "Data Library"], ["#/search", "Search"], ["#/smartSearch", "Smart Search"], ["#/outputs", "Outputs"]] },
  { title: "Reference", links: [["#/securityMaster", "Security Master"], ["#/feeds", "Feeds"], ["#/issues", "Issues"]] },
];

/** StewardIQ has fixed groups too (spec research-workbench, slice 7): Overview, then Engage, Vote · ProxyBeacon, Review and report. */
const STEWARDIQ_GROUPS: SidebarGroup[] = [
  { title: "StewardIQ", links: [["#/stewardiq", "Overview"]] },
  { title: "Engage", links: [["#/issuer360", "Issuer 360"], ["#/engagements", "Engagements"], ["#/engagements/universes", "Universes"], ["#/stewardship/drafting", "Drafting"]] },
  {
    title: "Vote · ProxyBeacon",
    links: [["#/proxybeacon", "ProxyBeacon"], ["#/proxybeacon/policy", "Policy"], ["#/proxybeacon/lab", "SEC lab"], ["#/proxybeacon/shadow", "Shadow and audit"], ["#/whatif", "What-If"]],
  },
  { title: "Review and report", links: [["#/stewardship/review", "Review Queue"], ["#/stewardship/reporting", "Reporting"]] },
];

/** The workspace whose groups the sidebar shows: Argus under `#/argus` (except the transition plan flow, which is Design Studio's),
 * on Home, Needs you and on routes no workspace owns. */
export function sidebarWorkspace(hash: string): Workspace {
  const owner = workspaceOfRoute(hash);
  const id = owner === "transitionIntel" || (hash.split("/")[1] !== "argus" && owner) ? owner : "argus";
  return WORKSPACES.find((w) => w.id === id)!;
}

export const sidebarGroupsFor = (w: Workspace): SidebarGroup[] =>
  w.id === "argus" ? ARGUS_GROUPS
    : w.id === "rdLab" ? RD_LAB_GROUPS
      : w.id === "transitionIntel" ? DESIGN_STUDIO_GROUPS
        : w.id === "stewardiq" ? STEWARDIQ_GROUPS
          : w.id === "dataHub" ? DATA_HUB_GROUPS
            : sidebarGroups(w);

/** The second segments of `#/argus/<segment>` that are screens; any other segment is a flow id. */
export const ARGUS_SCREENS = new Set(["new", "glasbox", "docs", "desk", "ledger", "settings", "run", "runs", "inspector", "review", "run-review", "ratings"]);

/** The link the hash is on: the longest href the hash equals or extends with `/...`; a flow's own screens count as New extraction, the Benchmarks tab as Definitions. */
export function currentHref(hash: string, hrefs: string[]): string | null {
  const [, tab, second] = hash.split("/");
  if (tab === "argus" && second && !ARGUS_SCREENS.has(second)) return "#/argus/new";
  if (tab === "backgroundAgents" && hrefs.includes("#/argus/runs")) return "#/argus/runs"; // Background Agents is reached from Run History
  if (tab === "definitions" && second === "benchmarks" && hrefs.includes("#/definitions/extraction")) return "#/definitions/extraction"; // a tab of Definitions, no link of its own
  return hrefs.reduce<string | null>((best, h) => ((hash === h || hash.startsWith(h + "/")) && h.length > (best?.length ?? 0) ? h : best), null);
}
