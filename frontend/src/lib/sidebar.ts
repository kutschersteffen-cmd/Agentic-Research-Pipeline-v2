import { stepHref, type Workspace } from "./processes.ts";

// What the sidebar shows: the current workspace's groups of screens, and which link is the current one.

type SidebarLink = [href: string, label: string];
export type SidebarGroup = { title: string; links: SidebarLink[] };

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

/** Argus View: the eight core screens in order. */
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
    ],
  },
];

/** Theme Lab: the overview and the five steps from a theme graph to approved ratings (Steffen 2026-12-22). */
export const RD_LAB_GROUPS: SidebarGroup[] = [
  { title: "Workflow", links: [["#/rdLab", "Themes & Radar"], ["#/research", "Research"]] },
  { title: "Company risks", links: [["#/risks", "Collection"], ["#/risks/all", "All risks"], ["#/risks/similar", "Similar risks"], ["#/risks/sectors", "By sector"], ["#/risks/companies", "By company"]] },
  {
    title: "Theme Builder",
    links: [
      ["#/rdLab/overview", "Overview"],
      ["#/rdLab/graph", "Theme Graph"],
      ["#/rdLab/activities", "Activities"],
      ["#/rdLab/schema", "Schema"],
      ["#/rdLab/companies", "Companies"],
      ["#/rdLab/results", "Results"],
    ],
  },
];

/** Design Studio: the reference library, the schemas, and the plans with their barriers. */
export const DESIGN_STUDIO_GROUPS: SidebarGroup[] = [
  {
    title: "Design Studio",
    links: [
      ["#/transition/reference", "Reference Library"],
      ["#/transition/workbench", "Schema Workbench"],
      ["#/transitionBarrier", "Transition Barriers"],
      ["#/transition/plans", "Plan Assessments"],
      ["#/transition/benchmarks", "Benchmarks"],
    ],
  },
];

/** Data Hub: its five pages (spec data-hub, decision 37). */
export const DATA_HUB_GROUPS: SidebarGroup[] = [
  {
    title: "Data Hub",
    links: [
      ["#/dataHub", "Overview"],
      ["#/feeds", "Feeds"],
      ["#/securityMaster", "Security Master"],
      ["#/release", "Release"],
      ["#/library", "Data Library"],
    ],
  },
];

/** StewardIQ: the pages of the Engagement Desk and the consolidated stewardship workbenches. */
const STEWARDIQ_GROUPS: SidebarGroup[] = [
  {
    title: "StewardIQ",
    links: [
      ["#/stewardiq", "Today"],
      ["#/stewardiq/companies", "Companies"],
      ["#/engagements", "Engagements"],
      ["#/stewardiq/voice", "VOICE influence"],
      ["#/stewardiq/tracker", "Outlook & Tracker"],
      ["#/stewardiq/reports/figures", "Reports"],
      ["#/stewardiq/standards", "Standards"],
      ["#/proxybeacon", "Proxy Desk"],
      ["#/stewardship/review", "Review Queue"],
      ["#/stewardiq/settings", "Settings"],
    ],
  },
];

export const sidebarGroupsFor = (w: Workspace): SidebarGroup[] =>
  w.id === "argus" ? ARGUS_GROUPS
    : w.id === "rdLab" ? RD_LAB_GROUPS
      : w.id === "transitionIntel" ? DESIGN_STUDIO_GROUPS
        : w.id === "stewardiq" ? STEWARDIQ_GROUPS
          : w.id === "dataHub" ? DATA_HUB_GROUPS
            : sidebarGroups(w);

/** The second segments of `#/argus/<segment>` that are screens; any other segment is a flow id. */
export const ARGUS_SCREENS = new Set(["new", "glasbox", "docs", "desk", "ledger", "run", "runs", "inspector", "review", "run-review", "projects"]);

/** The link the hash is on: the longest href the hash equals or extends with `/...`; a flow's own screens count as New extraction. */
export function currentHref(hash: string, hrefs: string[]): string | null {
  const [, tab, second] = hash.split("/");
  if (tab === "argus" && second && !ARGUS_SCREENS.has(second)) return "#/argus/new";
  if (tab === "transition" && second === "company") return "#/transition/plans"; // a company is opened from Plan Assessments
  if (tab === "backgroundAgents" && hrefs.includes("#/argus/runs")) return "#/argus/runs"; // Background Agents, reached by search, stands with Run history
  if (tab === "emergingThemes" && hrefs.includes("#/rdLab")) return "#/rdLab"; // the Theme Radar's signals, opened from Themes & Radar
  if (tab === "risks" && hrefs.includes("#/risks/all")) hash = second === "risk" ? "#/risks/all" : second === "company" ? "#/risks/companies" : hash; // one risk, one company
  if (tab === "whatif" && !hrefs.includes("#/whatif") && hrefs.includes("#/proxybeacon")) return "#/proxybeacon"; // a view of Proxy Desk
  if (tab === "stewardiq" && second === "log") return null; // the pane's button leads there and marks itself
  if (tab === "stewardiq" && second === "reports" && hrefs.includes("#/stewardiq/reports/figures")) return "#/stewardiq/reports/figures"; // every tab of Reports
  return hrefs.reduce<string | null>((best, h) => ((hash === h || hash.startsWith(h + "/")) && h.length > (best?.length ?? 0) ? h : best), null);
}
