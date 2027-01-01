// The one registry of workspaces and the business processes they run. The
// start page, the workspace pages and the navigation all read it, so a
// process changes in one place. A step links to the screen that does the
// work (often in another workspace: processes cross boxes) and names what it
// hands to the next step; `carried: false` marks a handoff re-entered by hand.
// Live state comes from the run store (`runTypes`) or the house stewardship
// flow (`stage`). See docs/PROCESS_VIEW.md.
import { REVIEWABLE_RUN_TYPES } from "./runs.ts";

export type Step = {
  tab: string;
  sub?: string; // deep-link param, e.g. a Steward Workflow stage, or `load/holdings`, or a query like `?mode=rfp`
  label: string;
  does: string;
  handsOn?: string;
  carried?: boolean;
  runTypes?: string[];
  /** A Steward Workflow stage whose open decisions this step owns. */
  stage?: string;
  /** Its flagged items wait on a later step (the Review Queue), so its state shows only running/failed/done. */
  reviewedElsewhere?: boolean;
  optional?: boolean;
  /** Not built yet: drawn dimmed and not linked. */
  planned?: boolean;
};
/** `run`: the process has an engine that runs it end to end ("Run process"); the others are walked step by step. */
export type Process = { id: string; title: string; cadence: string; outcome: string; steps: Step[]; run?: "extraction" | "monthly" };
export type WorkspaceId = "stewardiq" | "argus" | "transitionIntel" | "rdLab" | "dataHub";
export type Workspace = {
  id: WorkspaceId;
  name: string;
  /** Fits the sidebar and a start-page card title; `name` stays the page title. */
  short?: string;
  /** The label of the workspace row's first link (default: `short`, else `name`). */
  rowLabel?: string;
  purpose: string;
  /** Runs this workspace produces: its card's waiting/failed/running counts. */
  runTypes: string[];
  processes: Process[];
  /** Every screen of the workspace, for running a single step by hand. */
  screens: [href: string, label: string][];
  /** The screens the workspace row links, in order (default: all of `screens`). The others still belong here. */
  row?: string[];
  /** Screens under the row's "More" menu, in order. */
  more?: string[];
};

const REVIEWABLE = [...REVIEWABLE_RUN_TYPES];
const EXTRACTION_RUNS = ["extraction", "transition_plan"];

export const WORKSPACES: Workspace[] = [
  {
    id: "stewardiq",
    name: "StewardIQ",
    purpose: "Engage companies, vote, and track what they promise.",
    runTypes: [],
    screens: [
      ["#/stewardiq/companies", "Companies"],
      ["#/engagements", "Engagements"],
      ["#/proxybeacon", "Proxy Desk"],
      ["#/whatif", "What-If Simulator"],
      ["#/stewardship/review", "Review Queue"],
      ["#/stewardiq/reports/ledger", "Reports"],
      ["#/agent?mode=rfp", "RFP Answers"],
    ],
    row: ["#/stewardiq/companies", "#/engagements", "#/proxybeacon", "#/stewardship/review"],
    more: ["#/whatif", "#/stewardiq/reports/ledger", "#/agent?mode=rfp"],
    processes: [
      {
        id: "engage",
        title: "Engage",
        cadence: "Continuous",
        outcome: "Every issue has an owner, a next step, and reviewed outreach.",
        steps: [
          { tab: "stewardiq", sub: "companies", label: "Companies", does: "One page per company: engagements, objectives, commitments and votes.", handsOn: "Company page", carried: true },
          { tab: "engagements", label: "Engagements", does: "Open issues, who to engage next, and the thematic universes engagement starts from.", handsOn: "Open issues", carried: true },
        ],
      },
      {
        id: "client",
        title: "Stewardship reporting",
        cadence: "Quarterly",
        outcome: "Case studies and annual reporting compiled from engagement records.",
        steps: [
          { tab: "engagements", label: "Engagements", does: "Closed engagements, outcomes, and compiled case studies.", handsOn: "Engagement records", carried: true },
          { tab: "agent", sub: "?mode=presentation", label: "Presentations & Reports", does: "Assemble and style house decks." },
        ],
      },
      {
        id: "vote",
        title: "Vote",
        cadence: "Per meeting",
        outcome: "Every item of a proxy meeting has a recommendation from the house guidelines, with its evidence, that a person checked.",
        steps: [
          { tab: "proxybeacon", label: "Verify research", does: "Check the facts against the filing, then confirm or correct the recommendation of the house policy.", handsOn: "Ratings", carried: true },
          { tab: "proxybeacon", sub: "corrections", label: "Corrections", does: "What was wrong, and how many other recommendations it changes.", handsOn: "Corrections", carried: true },
          { tab: "proxybeacon", sub: "policy", label: "Voting Policy Engine", does: "Define policies, compare them with the provider and test them on past votes." },
        ],
      },
    ],
  },
  {
    id: "argus",
    name: "Argus View",
    purpose: "Extract cited data points from reports and score them.",
    // xbrl_fetch counts for the Argus card but is not in REVIEWABLE: it has nothing to review.
    runTypes: [...EXTRACTION_RUNS, "xbrl_fetch"],
    screens: [
      ["#/argus/new", "New extraction"],
      ["#/argus/inspector", "Inspector"],
    ],
    // Needs you is in the top bar.
    row: ["#/argus/new"],
    processes: [
      {
        id: "extract",
        title: "Extract and score",
        run: "extraction",
        cadence: "Per universe, refreshed when disclosures change",
        outcome: "Every company resolved and documented, every figure cited to a verified source, every flagged one reviewed, and tiers from a ratified template.",
        // The Argus flow's steps: Companies opens a new flow; the others are steps of a flow, so they open the Argus start page.
        steps: [
          { tab: "argus", sub: "new", label: "Companies", does: "Upload, pick a saved universe or add companies one by one, or take one handed over from Data Hub or Theme Lab; see what is already stored.", handsOn: "Companies", carried: true },
          { tab: "argus", label: "Identify", does: "Resolve each company to one issuer; ambiguous matches wait for review.", handsOn: "Resolved companies", carried: true, runTypes: ["identity"] },
          { tab: "argus", label: "Documents", does: "Discover and download annual, sustainability and proxy reports, or upload your own by type.", handsOn: "Documents", carried: true, runTypes: ["discovery"] },
          { tab: "argus", label: "Schema", optional: true, does: "Custom profile only: the data points to extract and their types.", handsOn: "Schema", carried: true },
          { tab: "argus", label: "Extract", does: "Custom schema, Financials, TNFD or Transition plan profile; every citation re-verified against its source.", handsOn: "Flagged figures", carried: true, runTypes: EXTRACTION_RUNS, reviewedElsewhere: true },
          { tab: "argus", sub: "review", label: "Review", does: "Approve, edit or reject every flagged figure.", handsOn: "Reviewed figures", carried: true, runTypes: REVIEWABLE },
        ],
      },
    ],
  },
  {
    id: "transitionIntel",
    name: "Design Studio",
    purpose: "Look up standards and build the schemas ARP reads with.",
    runTypes: ["transition_barrier_refresh", "transition_barrier_derivation"],
    screens: [
      ["#/transition/reference", "Reference Library"],
      ["#/transition/tables", "Reference Tables"],
      ["#/portfolios", "Portfolios"],
      ["#/transition/workbench", "Schema Workbench"],
      ["#/transition/benchmarks", "Benchmarks"],
      ["#/transition/plans", "Plan Assessments"],
      ["#/transitionBarrier", "Transition Barriers"],
      ["#/argus/new/transition_plan", "Transition Plans"],
    ],
    row: ["#/transition/reference", "#/transition/tables", "#/portfolios", "#/transition/workbench", "#/transition/benchmarks", "#/transition/plans", "#/transitionBarrier"],
    more: ["#/argus/new/transition_plan"],
    processes: [
      {
        id: "monitor",
        title: "Monthly monitoring",
        run: "monthly",
        cadence: "Monthly, after the holdings and ESG loads",
        outcome: "Every threshold breach and news controversy on a holding is an alert with an owner.",
        steps: [
          { tab: "feeds", sub: "load/holdings", label: "Load holdings", does: "Load the month's holdings and ESG data; the monthly run starts once both are in.", handsOn: "Month's snapshot", carried: true },
          { tab: "portfolios", sub: "alerts", label: "Alerts", does: "Threshold breaches and news controversies on holdings.", handsOn: "Open alerts", carried: true },
          { tab: "engagements", label: "StewardIQ, Engagements", does: "Open alerts raise stewardship triggers; prioritise and open engagements in StewardIQ." },
        ],
      },
      {
        id: "climate",
        title: "Climate transition review",
        cadence: "Annual, plus ad hoc before committees",
        outcome: "A tiered list of issuers to engage, each with a walk-vs-talk verdict and sector context.",
        steps: [
          { tab: "portfolios", sub: "all", label: "Portfolio analytics", does: "WACI, financed emissions and data coverage: where the carbon sits.", handsOn: "Holdings in scope", carried: true },
          { tab: "transitionBarrier", label: "Transition Barriers", does: "Sector × jurisdiction barriers: what can a company in this sector realistically commit to?", handsOn: "Sector context", runTypes: ["transition_barrier_refresh"] },
          { tab: "transition", sub: "plans", label: "Transition Plan", does: "64 indicators per issuer, walk vs. talk, each with a grounded citation (run by Argus).", handsOn: "Indicator scores", carried: true, runTypes: ["transition_plan"] },
          { tab: "engagements", label: "StewardIQ, Engagements", does: "Prioritise companies for engagement using transition plan results.", handsOn: "Who to engage next" },
          { tab: "agent", sub: "?mode=presentation", label: "Presentations & Reports", does: "Committee pack: the assessment with its evidence." },
        ],
      },
    ],
  },
  {
    id: "rdLab",
    name: "Theme Lab",
    rowLabel: "Overview",
    purpose: "Research themes and find the companies behind them.",
    runTypes: ["emerging_themes", "taxonomy_research", "theme", "calibration"],
    screens: [
      ["#/emergingThemes", "Theme Radar"],
      ["#/argus/desk", "Research Desk"],
      ["#/drivers", "Drivers"],
    ],
    row: ["#/emergingThemes", "#/argus/desk"],
    processes: [
      {
        id: "thematic",
        title: "Build a thematic universe",
        cadence: "Per idea",
        outcome: "A ratified theme, a reviewed universe and published scores.",
        steps: [
          { tab: "emergingThemes", label: "Spot", does: "Candidate themes from filings and news, gated on corporate action.", handsOn: "Promoted theme", carried: true, runTypes: ["emerging_themes"] },
          { tab: "rdLab", sub: "graph", label: "Define", does: "The theme's graph and activities, approved by a second person, then the schema.", handsOn: "Approved theme", carried: true, runTypes: ["taxonomy_research"] },
          { tab: "rdLab", sub: "companies", label: "Match", does: "Companies matched to activities with exposure estimates and cited rationale.", handsOn: "Theme universe", carried: true, runTypes: ["theme"], reviewedElsewhere: true },
          { tab: "rdLab", sub: "results", label: "Review", does: "Check and approve the ratings.", handsOn: "Reviewed universe", carried: true, runTypes: ["theme"] },
          { tab: "agent", sub: "?mode=presentation", label: "Report", does: "Committee deck." },
        ],
      },
    ],
  },
  {
    id: "dataHub",
    name: "Data Hub",
    purpose: "Load feeds, keep the data and the list of companies.",
    runTypes: [],
    screens: [
      ["#/feeds", "Feeds"],
      ["#/securityMaster", "Security Master"],
      ["#/checks", "Data Checks"],
      ["#/release", "Release"],
      ["#/library", "Data Library"],
    ],
    processes: [
      {
        id: "onboard",
        title: "Bring in new data",
        cadence: "Every month end",
        outcome: "One released state of holdings, index weights and ESG data, with every security matched to its company.",
        steps: [
          { tab: "feeds", label: "Load files", does: "Holdings, index weights, ESG data and the Security Master. ARP checks a file before it counts.", handsOn: "A new state", carried: true },
          { tab: "securityMaster", label: "Match securities", does: "Securities without a company, matched by their identifiers or by hand.", handsOn: "Matched holdings", carried: true },
          { tab: "dataHub", label: "Decide open points", does: "What stops the release, and what can be accepted with a reason.", handsOn: "A state that can be released", carried: true },
          { tab: "release", label: "Release", does: "The comparison with the state in use, sent to a second person. Every page shows it from then on." },
        ],
      },
    ],
  },
];

export const PROCESSES: Process[] = WORKSPACES.flatMap((w) => w.processes);
export const workspaceOfProcess = (id: string | undefined) => WORKSPACES.find((w) => w.processes.some((p) => p.id === id));

// Routes with their own place in the top bar never belong to a workspace.
const OWN_PLACE = new Set(["home", "review", "reporting", "agent"]);


/** The workspace a route belongs to, for the workspace row: the longest screens href the hash equals or extends,
 * else the workspace whose overview the tab is, else a process step's screen. */
export function workspaceOfRoute(hash: string): WorkspaceId | null {
  const tab = hash.replace(/^#\/?/, "").split(/[/?]/)[0];
  if (OWN_PLACE.has(tab)) return null;
  // A listed screen wins over the tab: #/argus/new/transition_plan is Transition Intel's, though its tab is argus.
  let best: [WorkspaceId, number] | null = null;
  for (const w of WORKSPACES)
    for (const [href] of w.screens)
      if ((hash === href || hash.startsWith(href + "/")) && (!best || href.length > best[1])) best = [w.id, href.length];
  if (best) return best[0];
  const own = WORKSPACES.find((w) => w.id === tab);
  if (own) return own.id;
  return WORKSPACES.find((w) => w.processes.some((p) => p.steps.some((s) => s.tab === tab)))?.id ?? null;
}

/** `sub` may hold more path parts (`load/holdings`) and a query (`?mode=rfp`), which stay as written. */
export const stepHref = (step: Step) => {
  const [path, query] = (step.sub ?? "").split("?");
  return `#/${[step.tab, ...path.split("/")].filter(Boolean).map(encodeURIComponent).join("/")}${query ? `?${query}` : ""}`;
};
