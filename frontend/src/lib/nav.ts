// Retired and moved routes: pure data and rules, so they are testable
// without rendering App. Ids are App's tab ids.

// Removed screens and the screen that now does their job.
const RETIRED: [string, string][] = [
  ["dashboard", "#/home"],
  ["tape", "#/inbox"],
  // The old Extraction screens: the Argus flow does their job (#/argus/new opens step 1 of a new flow).
  ["extraction", "#/argus"],
  ["argusUniverse", "#/argus/new"],
  ["identity", "#/argus/new"],
  ["discovery", "#/argus/new"],
  ["transitionPlan", "#/argus/new/transition_plan"],
  // #63-style StewardIQ addresses (spec stewardiq-navigation-design D3); only pages on main.
  ["stewardiq/monitor", "#/stewardiq/companies"],
  ["stewardiq/triage", "#/stewardship/review"],
  ["stewardiq/selection", "#/engagements/universes"],
  // The Engagement page, the Priority worklist and the Selection Workbench became Engagements (spec stewardiq-stewardos, slice 7).
  ["selection", "#/engagements/universes"],
  ["engagement", "#/engagements"],
  ["stewardship/workbench", "#/engagements"],
  ["stewardiq/reporting", "#/stewardiq/reports/ledger"],
  // Spec stewardiq-stewardos, slice 8: the Portfolio Monitor page is gone (the company page shows the company), and so is the Triage Inbox.
  ["portfolioMonitor", "#/stewardiq/companies"],
  ["triage", "#/stewardship/review"],
  // The Client overlay page is gone: its voting rules live under Policy and backtest (spec stewardiq-stewardos, slice 5).
  ["stewardiq/overlay", "#/proxybeacon/policy?tab=mandates"],
  ["stewardship/mandates", "#/proxybeacon/policy?tab=mandates"],
  // Spec new-screens, slice 8: Argus Documents is gone; its list of documents is the Data Library's.
  ["argus/docs", "#/library?kind=documents"],
];

// Moved screens: the rest of the path comes along, so `#/plans/<id>` opens `#/agent/<id>`.
const MOVED: [string, string][] = [
  ["plans", "agent"],
];

/** StewardIQ without Issuer 360, Drafting and Reporting (spec new-screens, slice 9). A company goes to its page, `Letters` and `Reports` are
 * where the work is now, and the old views of the policy are its tabs; the `version` stays. */
function stewardiqMoved(hash: string, query: string): string | null {
  const [head, a, b] = hash.replace(/^#\//, "").split("/");
  if (head === "issuer360" || head === "issuerWarRoom" || (head === "stewardiq" && a === "war-room")) {
    const company = head === "stewardiq" ? b : a;
    return company ? `#/companies/${company}/stewardship` : "#/stewardiq/companies";
  }
  if (head === "stewardship" && a === "drafting") return "#/engagements/letters";
  if (head === "stewardship" && a === "reporting") return "#/stewardiq/reports/ledger";
  if (head !== "proxybeacon" || a !== "policy") return null;
  const params = new URLSearchParams(query);
  const view = params.get("view");
  const tab = view && ({ guidelines: params.has("meeting") ? "mandates" : "positions", seasons: "seasons", rules: "tests" } as Record<string, string>)[view];
  if (view === "whatif") return params.has("version") ? `#/whatif?${new URLSearchParams({ version: params.get("version")! })}` : "#/whatif";
  if (!tab) return null;
  params.delete("view");
  return `#/proxybeacon/policy?${new URLSearchParams({ tab, ...Object.fromEntries(params) })}`;
}

/** The Refine screen (spec new-screens, slice 8) is gone: its picker is Agent ARP, an RFP's thread is the RFP page. A deck's thread
 * (`#/agent/refine/deck/<id>`) stays; Agent ARP moves a deck that belongs to a presentation to the presentation's thread. */
function refineMoved(path: string): string | null {
  const [, agent, refine, kind, id] = path.split("/");
  if (agent !== "agent" || refine !== "refine") return null;
  if (!id) return "#/agent"; // `refine`, `refine/rfp` and `refine/deck` without an id
  return kind === "rfp" ? `#/agent?mode=rfp&project=${id}` : null;
}

const OLD_REVIEW = "#/review";

/** `#/review[/<run type>/<run>]` (the Needs you screen, spec research-workbench slice 2): extraction and transition-plan runs go to
 * their Argus Review, theme runs to their theme in Theme Lab, everything else to the Inbox. */
function reviewMoved(path: string): string | null {
  if (path !== OLD_REVIEW && !path.startsWith(`${OLD_REVIEW}/`)) return null;
  const [type, run] = path.slice(OLD_REVIEW.length).split("/").filter(Boolean);
  if (!run) return "#/inbox";
  if (type === "extraction" || type === "transition_plan") return `#/argus/review/${run}`;
  return type === "theme" ? `#/theme/${run}` : "#/inbox";
}

const OLD_WALKTHROUGH = "#/argusWalkthrough";

/** `#/argusWalkthrough[/run[/<run>] | /<run>[/<company>…]]` as it is now: under `#/argus/walkthrough`, where the whole run is
 * `<run>` alone and the run list is `run`. Segments are kept as they were written, and so is the query. */
function walkthroughMoved(path: string, query: string): string | null {
  if (path !== OLD_WALKTHROUGH && !path.startsWith(`${OLD_WALKTHROUGH}/`)) return null;
  const parts = path.slice(OLD_WALKTHROUGH.length).split("/").filter(Boolean);
  const rest = parts[0] === "run" && parts.length > 1 ? parts.slice(1, 2) : parts;
  return `#/argus/walkthrough${rest.map((p) => `/${p}`).join("")}${query}`;
}

/** The ledger block (spec company-page, slice 3) that shows what an old ledger tab did. */
const BLOCK_OF_TAB: Record<string, string> = {
  profile: "risks", activities: "themes", trends: "financials", finances: "financials", segments: "segments",
  relations: "relations", transition: "transition", stewardship: "stewardship", holdings: "portfolios", sources: "documents",
};

/** The company address as it is now (spec company-page): `#/companies/<ref>` opens the overview; `.../facts`, `.../data`, the Argus ledger
 * of one company and any address with an old `?tab=` are the ledger, a known tab as `?open=<block>`; the Argus ledger list is the company list. */
function companiesMoved(path: string, query: string): string | null {
  const [head, first, second, ...rest] = path.replace(/^#\//, "").split("/");
  if (head === "argus" && first === "ledger" && !second) return "#/companies";
  if (rest.length > 0) return null;
  const [ref, tab] = head === "argus" && first === "ledger" ? [second, "data"] : head === "companies" ? [first, second] : [];
  if (!ref) return null;
  const oldTab = new URLSearchParams(query).get("tab");
  if (!tab && oldTab == null) return `#/companies/${ref}/overview`;
  if (tab && tab !== "data" && tab !== "facts" && (tab !== "ledger" || oldTab == null)) return null;
  const block = BLOCK_OF_TAB[oldTab ?? ""];
  return `#/companies/${ref}/ledger${block ? `?open=${block}` : ""}`;
}

/** The Argus screens spec research-workbench (slice 5) moved: Monitor is the run page, Run History is `#/argus/runs`, the Walkthrough is
 * part of the Inspector. A run id after `#/argus/monitor/` or `#/history/` is kept, and so is what follows a walkthrough's run. */
function argusMoved(path: string, query: string): string | null {
  const parts = path.replace(/^#\//, "").split("/");
  const [head, second, third] = parts;
  if (head === "history" && parts.length <= 2) return second ? `#/argus/runs?run=${second}` : "#/argus/runs";
  if (head !== "argus") return null;
  if (second === "ratings") return "#/argus";
  if (second === "settings") { // the settings are part of an extraction's Extraction Profile
    const flow = new URLSearchParams(query).get("flow");
    return flow ? `#/argus/${encodeURIComponent(flow)}/3` : "#/argus";
  }
  if (second === "monitor" && parts.length <= 3) return third ? `#/argus/run/${third}` : "#/argus";
  if (second !== "walkthrough") return null;
  const rest = parts.slice(2);
  if (rest.length === 0 || (rest.length === 1 && rest[0] === "run")) return "#/argus/inspector";
  return `#/argus/inspector/${rest.join("/")}${query}`;
}

/** The pages Theme Lab had before its five steps. A link to a theme or to a run opens that theme (`#/rdLab/theme/<id>`, `#/rdLab/run/<run>`
 * find its version); a page that is gone opens Themes & Radar. */
function themeLabMoved(hash: string): string | null {
  const [head, second, third, fourth] = hash.replace(/^#\//, "").split("/");
  if (["themes", "valueChain", "designStrategy"].includes(head)) return "#/rdLab";
  if (head === "theme" || (head === "rdLab" && second === "match")) {
    const run = head === "theme" ? second : third;
    return run ? `#/rdLab/run/${run}` : "#/rdLab/companies";
  }
  if (head === "rdLab" && second === "new") return "#/rdLab/graph";
  if (head !== "taxonomy") return null;
  if (!second || ["new", "draft", "authority"].includes(second)) return "#/rdLab/graph";
  if (second === "graph" && third && fourth) return `#/rdLab/activities/${third}/${fourth}`;
  return (second === "theme" || second === "open") && third ? `#/rdLab/theme/${third}` : "#/rdLab";
}

/** `#/reporting[/<id>]` and `#/rfp[/<id>]` are modes of Agent ARP (spec research-workbench, slice 8); only the id is kept: a deeper path or a
 * query on the old address has no other meaning. */
function agentModeMoved(path: string): string | null {
  const m = /^#\/(reporting|rfp)(?:\/([^/]+))?(?:\/.*)?$/.exec(path);
  if (!m) return null;
  const [mode, key] = m[1] === "reporting" ? ["presentation", "id"] : ["rfp", "project"];
  return `#/agent?mode=${mode}${m[2] ? `&${key}=${m[2]}` : ""}`;
}

/** Schemas have one place, the Schema Workbench, and benchmarks their own page (spec schema-workbench-a, "One workbench"). Definitions with
 * its two tabs, the Schema Studio and Plan Indicators led there before. A draft or a theme in the query is for `New schema`. */
function schemasMoved(path: string, query: string): string | null {
  const [, head, second, ...rest] = path.split("/");
  const old = head === "definitions" || (head === "transition" && (second === "schemas" || second === "indicators"));
  if (!old) return null;
  const kept = head === "definitions" ? rest.map((p) => `/${p}`).join("") : "";
  if (second === "benchmarks") return `#/transition/benchmarks${kept}${query}`;
  return `#/transition/workbench${kept || (/[?&](draft|theme)=/.test(query) ? "/new" : "")}${query}`;
}

/** The Design Studio pages spec new-screens (slice 6) took away: the start page is the Schema Workbench, Policies & Pathways is Transition
 * Barriers (its cell and sector pages became the change pages there), Evidence & Action-Barriers is a tab of the company page.
 * Segments are kept as they were written. */
function designStudioMoved(path: string): string | null {
  const [, head, second, third, fourth] = path.split("/");
  if (head === "transitionIntel") return "#/transition/workbench";
  if (head !== "transition") return null;
  if (second === "pathways") {
    if (third === "cell" && fourth) return `#/transitionBarrier/propose/${path.split("/").slice(4).join("/")}`;
    if (third === "sector" && fourth) return `#/transitionBarrier/pathways/${fourth}`;
    return third === "sectors" ? "#/transitionBarrier?tab=pathways" : "#/transitionBarrier";
  }
  if (second === "evidence") return third ? `#/transition/company/${third}?tab=questions` : "#/transition/plans";
  return null;
}

/** The pages of the Data Hub before spec data-hub, decision 37. Both searches are the Data Library's, with what was searched for. */
function dataHubMoved(path: string, query: string): string | null {
  const root = path.split("/")[1];
  if (root === "issues") return "#/dataHub";
  if (root === "outputs") return "#/library?kind=results";
  if (root !== "search" && root !== "smartSearch") return null;
  const q = new URLSearchParams(query).get("q");
  return `#/library${q ? `?${new URLSearchParams({ q })}` : ""}`;
}

const PORTFOLIO_MONITORING: Record<string, string> = {
  holdings: "#/feeds/load/holdings",
  monitoring: "#/portfolios/alerts",
  analytics: "#/portfolios/all/overview",
  ask: "#/portfolios/all/overview",
  emissions: "#/portfolios/all/emissions",
  profiles: "#/companies",
};

/** The old pages of the Portfolios area (spec portfolios-workspace, "Redirects"). `#/portfolios` once filtered by a saved group. */
function portfoliosMoved(path: string, query: string): string | null {
  const [, root, first, second] = path.split("/");
  if (root === "portfolio-monitoring") return PORTFOLIO_MONITORING[first] ?? "#/portfolios";
  if (root !== "portfolios") return null;
  if (first === "load" && !second) return PORTFOLIO_MONITORING.holdings;
  if (second === "climate") return `#/portfolios/${first}/emissions${query}`;
  return !first && query ? "#/portfolios" : null;
}

/** Where an old link to a removed or moved screen (or any path under it) lands, else null. `hash` may end in `?query`;
 * the walkthrough and the schemas keep it, and the Agent's modes drop it. */
export function redirectHash(full: string): string | null {
  const q = full.indexOf("?");
  const [hash, query] = q < 0 ? [full, ""] : [full.slice(0, q), full.slice(q)];
  const walkthrough = walkthroughMoved(hash, query);
  if (walkthrough) return redirectHash(walkthrough) ?? walkthrough;
  const argus = argusMoved(hash, query);
  if (argus) return argus;
  const company = companiesMoved(hash, query);
  if (company) return company;
  const themeLab = themeLabMoved(hash);
  if (themeLab) return themeLab;
  const schemas = schemasMoved(hash, query);
  if (schemas) return schemas;
  const designStudio = designStudioMoved(hash);
  if (designStudio) return designStudio;
  const portfolios = portfoliosMoved(hash, query);
  if (portfolios) return portfolios;
  const dataHub = dataHubMoved(hash, query);
  if (dataHub) return dataHub;
  const stewardiq = stewardiqMoved(hash, query);
  if (stewardiq) return stewardiq;
  const review = reviewMoved(hash);
  if (review) return review;
  const refine = refineMoved(hash);
  if (refine) return refine;
  const agentMode = agentModeMoved(hash);
  if (agentMode) return agentMode;
  const under = (id: string) => hash === `#/${id}` || hash.startsWith(`#/${id}/`);
  const moved = MOVED.find(([id]) => under(id));
  if (moved) return `#/${moved[1]}${hash.slice(`#/${moved[0]}`.length)}`;
  const hit = RETIRED.find(([id]) => under(id));
  return hit ? hit[1] : null;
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
