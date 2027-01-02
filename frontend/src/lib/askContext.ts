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

type AskKind = "Home" | "Workspace" | "Run" | "Company" | "Theme" | "Project";
/** What the Ask tab asks about: shown as `label` over `kind`, sent as `context` (spec app-a1b-layout, slice 2). */
export type AskPage = { label: string; kind: AskKind; context: TurnContext };

export type OutputFormatId =
  | "auto"
  | "executive_brief"
  | "voting_executive_summary"
  | "issuer_dossier"
  | "portfolio_table"
  | "vote_rationale"
  | "rfp_answer"
  | "client_voice_report"
  | "data_extract"
  | "deck_storyline";

export const OUTPUT_FORMATS: readonly { id: OutputFormatId; label: string }[] = [
  { id: "auto", label: "Format: Auto (Agent proposes)" },
  { id: "executive_brief", label: "Executive Brief" },
  { id: "voting_executive_summary", label: "Voting Executive Summary" },
  { id: "issuer_dossier", label: "Issuer Dossier" },
  { id: "portfolio_table", label: "Portfolio Table" },
  { id: "vote_rationale", label: "Vote Rationale" },
  { id: "rfp_answer", label: "RFP / Client Answer" },
  { id: "client_voice_report", label: "Client VOICE Report" },
  { id: "data_extract", label: "Data Extract" },
  { id: "deck_storyline", label: "Deck Storyline" },
] as const;

/** Attach an explicit output format directive when the user selects one of the canonical formats. */
export function formatQuestion(question: string, format: OutputFormatId): string {
  const trimmed = question.trim();
  if (!trimmed || format === "auto") return trimmed;
  const label = OUTPUT_FORMATS.find((f) => f.id === format)?.label;
  return label ? `${trimmed}\n[Output format: ${label}]` : trimmed;
}

/** A page of an Argus project: its id, and what the address of the tab Calculations holds (`calculations/<calculation>/<company>?year=<y>`). */
function projectContext(projectId: string, more: string[], params: URLSearchParams): TurnContext {
  const [page, calculation, company] = more;
  const year = Number(params.get("year"));
  const held = page === "calculations";
  return {
    workspace: "argus", project_id: projectId,
    ...(held && calculation ? { calculation_id: calculation } : {}), ...(held && calculation && company ? { company_id: company } : {}),
    ...(held && Number.isInteger(year) && year > 0 ? { year } : {}),
  };
}

/** The page open at `hash` (`#/argus/run/R1`) as an Ask target. `title` is the page's title, as the tab shows it without ` · ARP`. */
export function askContext(hash: string, title: string): AskPage {
  const [rawPath, rawQuery = ""] = hash.replace(/^#\/?/, "").split("?");
  const [tab, a, b, ...more] = rawPath.split("/").map(safeDecode);
  const params = new URLSearchParams(rawQuery);
  if ((tab === "rfp" || (tab === "agent" && params.get("mode") === "rfp")) && params.get("project")) {
    return {
      label: title || "RFP Answers",
      kind: "Workspace",
      context: { workspace: "stewardiq", document: { kind: "rfp", id: params.get("project")! } },
    };
  }
  if (tab === "argus" && a === "projects" && b && b !== "new") return { label: title, kind: "Project", context: projectContext(b, more, params) };
  if (tab === "argus" && b && ["monitor", "run", "inspector", "review"].includes(a)) return { label: title, kind: "Run", context: { workspace: "argus", run_id: b } };
  if (tab === "argus" && a === "ledger" && b) return { label: title, kind: "Company", context: { workspace: "argus", company_id: b } };
  if (tab === "companies" && a) return { label: title, kind: "Company", context: { workspace: "data_hub", company_id: a } };
  if (tab === "taxonomy" && b && (a === "theme" || a === "graph")) return { label: title, kind: "Theme", context: { workspace: "rd_lab", taxonomy_id: b } };
  const id = workspaceOfRoute(hash) ?? (tab === "argus" ? "argus" : null);
  if (id) return { label: tab === "portfolios" ? "Portfolios" : WORKSPACES.find((w) => w.id === id)!.name, kind: "Workspace", context: { workspace: TURN_WORKSPACE[id] } };
  return { label: HOME_LABEL, kind: "Home", context: { workspace: "home" } };
}

/** Two questions to start with, by what the Ask tab asks about. */
const SUGGESTIONS: Record<AskKind, string[]> = {
  Home: ["Which runs failed?", "Which items wait longest?"],
  Workspace: ["Which runs failed?", "Which issues are open?"],
  Run: ["Which values in this run need review?", "Which values were flagged and why?"],
  Company: ["Which documents back this company's latest values?", "What changed since the last report?"],
  Theme: ["Which companies are exposed to this theme?", "Which sources back this theme?"],
  Project: ["Which calculations are still open?", "Run the calculations"],
};

/** Workspace-tailored starter prompts for the Ask drawer. */
const WORKSPACE_SUGGESTIONS: Record<TurnContext["workspace"], string[]> = {
  home: SUGGESTIONS.Home,
  stewardiq: [
    "What is our stance on Big Tech governance, how have we voted historically, and have we engaged?",
    "Which portfolio companies have VOICE-eligible engagements and what progress did they make?",
  ],
  argus: ["Which extraction runs failed or need review?", "Which flagged values lack source citations?"],
  transition: ["Which companies show walk-vs-talk gaps on transition targets?", "Which CapEx alignment claims lack evidence?"],
  rd_lab: ["Which companies have the highest theme exposure?", "Which emerging themes have new evidence?"],
  data_hub: ["Which issuers are missing latest XBRL filings?", "Which datasets have open reconciliation flags?"],
};

/** Context-aware starter suggestions for the Ask drawer based on page kind, workspace, and open document. */
export function suggestionsFor(page: AskPage): string[] {
  if (page.context.document?.kind === "rfp") {
    return [
      "Summarize our AM Stewardship Policy stance and verified external voting counts for this RFP",
      "Which VOICE-eligible engagements are approved for external client reporting?",
    ];
  }
  if (page.kind === "Workspace") {
    return WORKSPACE_SUGGESTIONS[page.context.workspace] ?? SUGGESTIONS.Workspace;
  }
  if (page.kind === "Company" && page.context.workspace === "stewardiq") {
    return [
      "Summarize this issuer's proxy voting history, overrides, and engagement milestones",
      "What are the open stewardship objectives and VOICE level for this company?",
    ];
  }
  return SUGGESTIONS[page.kind];
}
