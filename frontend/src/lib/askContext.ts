import { safeDecode } from "./nav";
import { WORKSPACES, workspaceOfRoute, type WorkspaceId } from "./processes";
import type { TurnContext } from "../types";

/** The agent turn router's name for each workspace (spec agent-panel D2). */
const TURN_WORKSPACE: Record<WorkspaceId, TurnContext["workspace"]> = {
  stewardiq: "stewardiq", argus: "argus", transitionIntel: "transition", rdLab: "rd_lab", dataHub: "data_hub",
};

const HOME_LABEL = "Everything you can see";

/** The name of a turn-router workspace as the Chats list shows it. */
export const turnWorkspaceName = (workspace: string): string =>
  workspace === "home" ? "Home" : WORKSPACES.find((w) => TURN_WORKSPACE[w.id] === workspace)?.name ?? workspace;

export type AskKind = "Home" | "Workspace" | "Run" | "Company" | "Theme";
/** What the drawer asks about: shown as `label` over `kind`, sent as `context` (spec app-a1b-layout, slice 2). */
export type AskPage = { label: string; kind: AskKind; context: TurnContext };

/** The page open at `hash` (`#/argus/monitor/R1`) as an Ask target. `title` is the page's title without ` · ARP`. */
export function askContext(hash: string, title: string): AskPage {
  const [tab, a, b] = hash.replace(/^#\/?/, "").split("?")[0].split("/").map(safeDecode);
  if (tab === "argus" && b && ["monitor", "inspector", "review"].includes(a)) return { label: title, kind: "Run", context: { workspace: "argus", run_id: b } };
  if (tab === "argus" && a === "ledger" && b) return { label: title, kind: "Company", context: { workspace: "argus", company_id: b } };
  if (tab === "companies" && a) return { label: title, kind: "Company", context: { workspace: "data_hub", company_id: a } };
  if (tab === "taxonomy" && b && (a === "theme" || a === "graph")) return { label: title, kind: "Theme", context: { workspace: "rd_lab", taxonomy_id: b } };
  const id = workspaceOfRoute(hash) ?? (tab === "argus" ? "argus" : null);
  if (id) return { label: WORKSPACES.find((w) => w.id === id)!.name, kind: "Workspace", context: { workspace: TURN_WORKSPACE[id] } };
  return { label: HOME_LABEL, kind: "Home", context: { workspace: "home" } };
}

/** The page title, as App sets it (`Argus View · ARP`), without its ending. */
export const pageTitle = (): string => document.title.replace(/ · ARP$/, "");

/** Two questions to start with, by what the drawer asks about. */
export const SUGGESTIONS: Record<AskKind, string[]> = {
  Home: ["Which runs failed?", "Which items wait longest?"],
  Workspace: ["Which runs failed?", "Which issues are open?"],
  Run: ["Which values in this run need review?", "Which values were flagged and why?"],
  Company: ["Which documents back this company's latest values?", "What changed since the last report?"],
  Theme: ["Which companies are exposed to this theme?", "Which sources back this theme?"],
};
