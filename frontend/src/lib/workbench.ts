import { workspaceOfRoute, type WorkspaceId } from "./processes.ts";
import type { LineIconName } from "./lineIcons.ts";

// The workbench's rail and list pane (spec research-workbench, slice 1): which area an address belongs to.

export type ObjectArea = "home" | "inbox" | "companies" | "portfolios" | "agent";
export type AreaId = ObjectArea | WorkspaceId;

/** The research objects on the rail, in order: id, name (also the line icon's name), address. */
export const RAIL_OBJECTS: { id: ObjectArea; name: LineIconName; href: string }[] = [
  { id: "home", name: "Home", href: "#/home" },
  { id: "inbox", name: "Inbox", href: "#/inbox" },
  { id: "companies", name: "Companies", href: "#/companies" },
  { id: "portfolios", name: "Portfolios", href: "#/portfolios" },
  { id: "agent", name: "Agent ARP", href: "#/agent" },
];

/** The line icon of each workspace. */
export const WORKSPACE_ICON: Record<WorkspaceId, LineIconName> = {
  argus: "Argus View", rdLab: "Theme Lab", stewardiq: "StewardIQ", transitionIntel: "Design Studio", dataHub: "Data Hub",
};

/** Where a workspace opens: Design Studio opens its Schema Workbench, every other workspace its own overview. */
export const workspaceHref = (id: WorkspaceId): string => (id === "transitionIntel" ? "#/transition/workbench" : `#/${id}`);

/** The workspaces on the rail, in order. */
export const RAIL_WORKSPACES: WorkspaceId[] = ["argus", "rdLab", "stewardiq", "transitionIntel", "dataHub"];

const OBJECTS = new Set<string>(RAIL_OBJECTS.map((o) => o.id));

// First segments that belong to an area although the workspace screen lists (processes.ts) do not name them; keep this to what
// workspaceOfRoute cannot say.
const TAB_AREA: Record<string, AreaId> = {
  reports: "agent",
  argus: "argus", backgroundAgents: "agent",
  rdLab: "rdLab", themes: "rdLab", emergingThemes: "rdLab", taxonomy: "rdLab", theme: "rdLab", research: "rdLab", risks: "rdLab",
  stewardiq: "stewardiq", engagements: "stewardiq", proxybeacon: "stewardiq", whatif: "stewardiq", stewardship: "stewardiq",
  transitionIntel: "transitionIntel", definitions: "transitionIntel", transition: "transitionIntel",
};

/** The area a route (`#/...`, no query) belongs to: the rail item that is current and the list pane that shows. null: none. */
export function areaOf(hash: string): AreaId | null {
  const tab = hash.replace(/^#\/?/, "").split("/")[0];
  if (OBJECTS.has(tab)) return tab as ObjectArea;
  return TAB_AREA[tab] ?? workspaceOfRoute(hash);
}

/** The list pane an area has: workspaces show their screen tree in the dedicated Left Panel (Argus draws its own);
 * Home and Inbox have no left panel so triage and overview stay clean and focused. */
export function listOf(area: AreaId | null): { root: string; workspace: WorkspaceId; name: string } | { root: string; workspace: null; name?: string } | null {
  if (!area || area === "home" || area === "inbox") return null;
  if (area === "agent") return { root: "#/agent", workspace: null, name: "Agent ARP" };
  if (area === "portfolios") return { root: "#/portfolios", workspace: null };
  if (area === "companies") return { root: "#/companies", workspace: null };
  const names: Record<WorkspaceId, string> = {
    argus: "Argus View",
    rdLab: "Theme Lab",
    stewardiq: "StewardIQ",
    transitionIntel: "Design Studio",
    dataHub: "Data Hub",
  };
  return { root: workspaceHref(area), workspace: area, name: names[area] };
}
