// Sidebar, hubs and retired routes: pure data and rules, so they are testable
// without rendering App. Ids are App's tab ids.

/** The sidebar, top to bottom. Every other screen is reached from a workspace
 * page, a hub tab, Start or the command palette. */
/** Screens that share a tab strip above the page. Every id keeps its own
 * route, so deep links and Processes steps still land. */
export const HUBS: { label: string; tabs: [string, string][] }[] = [
  { label: "Themes", tabs: [["themes", "Dossiers"], ["emergingThemes", "Emerging themes"]] },
  { label: "Runs", tabs: [["history", "Run history"], ["agent", "Agent"], ["backgroundAgents", "Standing agents"]] },
];

// Removed screens and the screen that now does their job (longest prefix wins).
const RETIRED: [string, string][] = [
  ["dashboard", "#/home"],
  ["tape", "#/review"],
  // The old Extraction screens: the Argus flow does their job (#/argus/new opens step 1 of a new flow).
  ["extraction", "#/argus"],
  ["argusUniverse", "#/argus/new"],
  ["identity", "#/argus/new"],
  ["discovery", "#/argus/new"],
  ["transitionPlan", "#/argus/new/transition_plan"],
  // StewardIQ 7-workspace consolidation (Feature F28): retire legacy StewardWorkflow, EngagementDashboard & Risk sub-tabs.
  ["stewardiq/cockpit", "#/stewardiq/triage"],
  ["stewardship/monitoring", "#/stewardiq/monitor"],
  ["stewardship/selection", "#/stewardiq/selection"],
  ["stewardship/drafting", "#/stewardiq/war-room"],
  ["stewardship/tracking", "#/stewardiq/war-room"],
  ["stewardship/voting", "#/stewardiq/triage"],
  ["stewardship/checkpoint", "#/stewardiq/triage"],
  ["stewardship/policy", "#/stewardiq/policy"],
  ["stewardship/program", "#/stewardiq/overlay"],
  ["stewardship/client_policy", "#/stewardiq/overlay"],
  ["stewardship/reporting", "#/stewardiq/reporting"],
  ["stewardship", "#/stewardiq/triage"],
  ["steward-workflow", "#/stewardiq/triage"],
  ["engagements", "#/stewardiq/war-room"],
  ["engagement", "#/stewardiq/war-room"],
  ["portfolio-monitoring/monitoring", "#/stewardiq/monitor"],
  ["portfolio-monitoring/companies", "#/stewardiq/monitor"],
  ["portfolio-monitoring/ask", "#/stewardiq/monitor"],
  ["portfolio-monitoring/alerts", "#/stewardiq/monitor"],
];

// Moved screens: the rest of the path comes along, so `#/plans/<id>` opens `#/agent/<id>`.
const MOVED: [string, string][] = [["plans", "agent"]];

/** Where an old link to a removed or moved screen (or any path under it) lands, else null. Preserves query strings. */
export function redirectHash(hash: string): string | null {
  if (!hash || typeof hash !== "string") return null;
  const qIdx = hash.indexOf("?");
  const base = qIdx >= 0 ? hash.slice(0, qIdx) : hash;
  const query = qIdx >= 0 ? hash.slice(qIdx) : "";
  const under = (id: string) => base === `#/${id}` || base.startsWith(`#/${id}/`);
  const moved = MOVED.find(([id]) => under(id));
  if (moved) return `#/${moved[1]}${base.slice(`#/${moved[0]}`.length)}${query}`;
  const hit = RETIRED.find(([id]) => under(id));
  if (!hit) return null;
  const target = hit[1];
  if (!query) return target;
  return target.includes("?") ? `${target}&${query.slice(1)}` : `${target}${query}`;
}

/** Opening ARP with no page in the address (or #/welcome) lands on the landing page;
 * every other hash routes as before, so direct links keep working. */
export const entryTab = (hash: string): "welcome" | null =>
  ["", "#", "#/", "#/welcome"].includes(hash) ? "welcome" : null;

/** `decodeURIComponent`, but a malformed `%` sequence comes back as it was instead of throwing. */
export function safeDecode(s: string): string {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}
