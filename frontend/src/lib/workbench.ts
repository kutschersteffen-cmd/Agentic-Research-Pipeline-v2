import { WORKSPACES, workspaceOfRoute, type WorkspaceId } from "./processes.ts";
import { ARGUS_SCREENS } from "./sidebar.ts";

// The workbench's rail and list pane (spec research-workbench, slice 1): which area an address belongs to.

export type ObjectArea = "home" | "inbox" | "companies" | "portfolios" | "agent";
export type AreaId = ObjectArea | WorkspaceId;

/** The research objects on the rail, in order: id, name, address, 16 px line icon. */
export const RAIL_OBJECTS: { id: ObjectArea; name: string; href: string; icon: string }[] = [
  { id: "home", name: "Home", href: "#/home", icon: "M2 7.5 8 2.5l6 5M3.5 6.5v7h9v-7" },
  { id: "inbox", name: "Inbox", href: "#/inbox", icon: "M2 9h3.5l1 1.5h3L11 9h3M2 9l1.5-5.5h9L14 9v4.5H2z" },
  { id: "companies", name: "Companies", href: "#/companies", icon: "M3 14V3.5h6V14M9 7h4v7M5.5 6H7M5.5 8.5H7M5.5 11H7" },
  { id: "portfolios", name: "Portfolios", href: "#/portfolios", icon: "M8 2.5a5.5 5.5 0 1 0 5.5 5.5H8zM9.5 2.7A5.5 5.5 0 0 1 13.3 6.5H9.5z" },
  { id: "agent", name: "Notes & reports", href: "#/agent", icon: "M4 2h5.5L12.5 5v9H4zM9.5 2v3h3M6 8h4M6 10.5h4" },
];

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

// The Argus pages that stand alone: a run, the run history, the Inspector and Argus Review have no list pane.
const ARGUS_FULL = new Set(["run", "runs", "inspector", "review"]);

/** The list pane an area has at `hash` (`#/...`, no query): the workspaces list their screens (`workspace`) and, in Argus, what the pane holds (`kind`);
 * Notes & reports has a pane its page publishes, the `name` of its slot; Portfolios its saved groups (neither). `root` is the address of the area's own
 * page. null: no list pane. */
export function listOf(area: AreaId | null, hash = ""): { root: string; workspace: WorkspaceId; name: string; kind: ListKind } | { root: string; workspace: null; name?: string } | null {
  if (area === "agent") return { root: "#/agent", workspace: null, name: "Notes & reports" };
  if (area === "portfolios") return { root: "#/portfolios", workspace: null };
  if (area === "companies") return { root: "#/companies", workspace: null };
  const w = WORKSPACES.find((x) => x.id === area);
  if (!w) return null;
  const root = `#/${w.id}`;
  if (w.id !== "argus" || hash.replace(/^#\/?/, "").split("/")[0] !== "argus") return { root, workspace: w.id, name: w.name, kind: "links" };
  const second = hash.replace(/^#\/?/, "").split("/")[1];
  if (!second) return { root, workspace: w.id, name: w.name, kind: "runs" };
  if (ARGUS_FULL.has(second)) return null;
  return { root, workspace: w.id, name: w.name, kind: ARGUS_SCREENS.has(second) && second !== "new" ? "links" : "flow" };
}
