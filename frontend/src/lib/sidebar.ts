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

/** Argus View: the eight core screens in order (Settings & Background Agents are linked in-page). */
export const ARGUS_GROUPS: SidebarGroup[] = [
  {
    title: "Argus View",
    links: [
      ["#/argus", "Overview"],
      ["#/argus/new", "New extraction"],
      ["#/argus/glasbox", "Progress"],
      ["#/argus/review", "Open reviews"],
      ["#/argus/runs", "Run history"],
      ["#/argus/inspector", "Inspector"],
      ["#/argus/desk", "Research Desk"],
      ["#/argus/docs", "Documents"],
    ],
  },
];

/** Theme Lab: the overview and the five steps from a theme graph to approved ratings (Steffen 2026-12-22). */
export const RD_LAB_GROUPS: SidebarGroup[] = [
  { title: "Workflow", links: [["#/rdLab", "Themes & Radar"]] },
  {
    title: "Theme Builder",
    links: [
      ["#/rdLab/graph", "Theme Graph"],
      ["#/rdLab/activities", "Activities"],
      ["#/rdLab/schema", "Schema"],
      ["#/rdLab/companies", "Companies"],
      ["#/rdLab/results", "Results"],
    ],
  },
];

/** Portfolios: consolidated portfolio workbench + Alerts & Rules (Holdings Intake, Emissions, Profiles & Ask live as in-page tabs). */
export const PORTFOLIO_GROUPS: SidebarGroup[] = [
  {
    title: "Portfolios",
    links: [
      ["#/portfolios", "All portfolios"],
      ["#/portfolio-monitoring/monitoring", "Alerts & Rules"],
    ],
  },
];

/** Agent ARP: single entry point (Notes & Ask, Presentations & Reports, and RFP Answers switch inline). */
export const NOTES_GROUPS: SidebarGroup[] = [
  {
    title: "Agent ARP",
    links: [["#/agent", "Agent ARP"]],
  },
];

/** Design Studio: its methodology workbenches. */
export const DESIGN_STUDIO_GROUPS: SidebarGroup[] = [
  {
    title: "Design Studio",
    links: [
      ["#/transition/reference", "Reference Library"],
      ["#/transition/frameworks", "Frameworks"],
      ["#/transition/workbench", "Schema Workbench (new)"],
      ["#/definitions/extraction", "Schemas & Indicators"],
      ["#/transitionBarrier", "Transition Barriers"],
      ["#/transition/plans", "Plan Assessments"],
      ["#/transition/scorecard", "Rules & Scoring"],
    ],
  },
];

/** Data Hub: three consolidated data & reference workbenches. */
export const DATA_HUB_GROUPS: SidebarGroup[] = [
  {
    title: "Data Hub",
    links: [
      ["#/library", "Library & Search"],
      ["#/securityMaster", "Security Master"],
      ["#/feeds", "Feeds & Issues"],
    ],
  },
];

/** StewardIQ: four consolidated stewardship workbenches. */
const STEWARDIQ_GROUPS: SidebarGroup[] = [
  {
    title: "StewardIQ",
    links: [
      ["#/engagements", "Engagements"],
      ["#/proxybeacon", "ProxyDesk"],
      ["#/stewardship/review", "Review Queue"],
      ["#/stewardship/reporting", "Reporting"],
    ],
  },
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
export const ARGUS_SCREENS = new Set(["new", "glasbox", "docs", "desk", "ledger", "settings", "run", "runs", "inspector", "review", "run-review", "projects"]);

/** The link the hash is on: the longest href the hash equals or extends with `/...`; a flow's own screens count as New extraction, the Benchmarks tab as Definitions. */
export function currentHref(hash: string, hrefs: string[]): string | null {
  const [, tab, second] = hash.split("/");
  if (tab === "argus" && second && !ARGUS_SCREENS.has(second)) return "#/argus/new";
  if (tab === "transition" && second === "company") return "#/transition/plans"; // a company is opened from Plan Assessments
  if (tab === "backgroundAgents" && hrefs.includes("#/argus/runs")) return "#/argus/runs"; // Background Agents is reached from Run History
  if (tab === "definitions" && second === "benchmarks" && hrefs.includes("#/definitions/extraction")) return "#/definitions/extraction"; // a tab of Definitions, no link of its own
  return hrefs.reduce<string | null>((best, h) => ((hash === h || hash.startsWith(h + "/")) && h.length > (best?.length ?? 0) ? h : best), null);
}
