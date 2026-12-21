import { workspaceOfRoute, type WorkspaceId } from "./processes.ts";
import type { LineIconName } from "./lineIcons.ts";
import { ARGUS_SCREENS } from "./sidebar.ts";

// The workbench's rail and list pane (spec research-workbench, slice 1): which area an address belongs to.

export type ObjectArea = "home" | "inbox" | "companies" | "portfolios" | "agent";
export type AreaId = ObjectArea | WorkspaceId;

/** The research objects on the rail, in order: id, name (also the line icon's name), address. */
export const RAIL_OBJECTS: { id: ObjectArea; name: LineIconName; href: string }[] = [
  { id: "home", name: "Home", href: "#/home" },
  { id: "inbox", name: "Inbox", href: "#/inbox" },
  { id: "companies", name: "Companies", href: "#/companies" },
  { id: "portfolios", name: "Portfolios", href: "#/portfolios" },
  { id: "agent", name: "Notes & reports", href: "#/agent" },
];

/** The line icon of each workspace. */
export const WORKSPACE_ICON: Record<WorkspaceId, LineIconName> = {
  argus: "Argus View", rdLab: "Theme Lab", stewardiq: "StewardIQ", transitionIntel: "Design Studio", dataHub: "Data Hub",
};

/** The workspaces on the rail, in order. */
export const RAIL_WORKSPACES: WorkspaceId[] = ["argus", "rdLab", "stewardiq", "transitionIntel", "dataHub"];

const OBJECTS = new Set<string>(RAIL_OBJECTS.map((o) => o.id));

// First segments that belong to an area although the workspace screen lists (processes.ts) do not name them; keep this to what
// workspaceOfRoute cannot say. `portfolio-monitoring` still opens Holdings Intake and the alert rules, which Portfolios does not replace.
const TAB_AREA: Record<string, AreaId> = {
  "portfolio-monitoring": "portfolios",
  argus: "argus", backgroundAgents: "argus",
  rdLab: "rdLab", themes: "rdLab", emergingThemes: "rdLab", taxonomy: "rdLab", theme: "rdLab",
  stewardiq: "stewardiq", issuer360: "stewardiq", engagements: "stewardiq", proxybeacon: "stewardiq", whatif: "stewardiq", stewardship: "stewardiq",
  transitionIntel: "transitionIntel", definitions: "transitionIntel", transition: "transitionIntel",
};

/** The area a route (`#/...`, no query) belongs to: the rail item that is current and the list pane that shows. null: none. */
export function areaOf(hash: string): AreaId | null {
  const tab = hash.replace(/^#\/?/, "").split("/")[0];
  if (OBJECTS.has(tab)) return tab as ObjectArea;
  return TAB_AREA[tab] ?? workspaceOfRoute(hash);
}

/** What an area's list pane holds: the workspace's screens as links, Argus View's runs, or the steps of an Argus flow. */
export type ListKind = "links" | "runs" | "flow";

/** The list pane an area has at `hash`: workspaces show their screen tree in the dedicated Left Panel;
 * Argus shows RunsList on `#/argus`, FlowStepList on `#/argus/new` and `#/argus/<flowId>`, and screen links elsewhere;
 * Home and Inbox have no left panel so triage and overview stay clean and focused. */
export function listOf(area: AreaId | null, hash = ""): { root: string; workspace: WorkspaceId; name: string; kind: ListKind } | { root: string; workspace: null; name?: string } | null {
  if (!area || area === "home" || area === "inbox") return null;
  if (area === "agent") return { root: "#/agent", workspace: null, name: "Notes & reports" };
  if (area === "portfolios") return { root: "#/portfolios", workspace: null };
  if (area === "companies") return { root: "#/companies", workspace: null };
  if (area === "argus") {
    const [tab, second] = hash.replace(/^#\/?/, "").split("/");
    const kind: ListKind = tab === "argus" && !second ? "runs"
      : tab === "argus" && (second === "new" || !ARGUS_SCREENS.has(second)) ? "flow"
        : "links";
    return { root: "#/argus", workspace: "argus", name: "Argus View", kind };
  }
  const names: Record<WorkspaceId, string> = {
    argus: "Argus View",
    rdLab: "Theme Lab",
    stewardiq: "StewardIQ",
    transitionIntel: "Design Studio",
    dataHub: "Data Hub",
  };
  return { root: `#/${area}`, workspace: area, name: names[area], kind: "links" };
}
