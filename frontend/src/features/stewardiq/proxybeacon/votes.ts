import { typedApi, unwrap } from "../../../api/typedClient";
import type { Me } from "../../../lib/reviewKeys";
import type { S } from "../../../types";

// ProxyBeacon (spec stewardiq-stewardos, slice 3): the voting routes and what the board derives from them.

export type MeetingRow = S["MeetingRow"];
export type MeetingDetail = S["MeetingDetail"];
export type MeetingItem = S["MeetingItem"];
export type MeetingFact = S["MeetingFact"];
export type Recommendation = S["Recommendation"];
export type TraceEntry = S["TraceEntry"];
export type FreezeDetail = S["FreezeDetail"];
export type CheckResult = S["CheckResult"];
export type Disagreement = S["Disagreement"];
export type SplitMatrix = S["SplitMatrix"];
export type ClientException = S["ClientException"];

const meetingPath = (meeting_id: string) => ({ params: { path: { meeting_id } } });
const recPath = (rec_id: string) => ({ params: { path: { rec_id } } });

export const voteKeys = {
  meetings: ["stewardiq", "vote", "meetings"] as const,
  meeting: (id: string) => ["stewardiq", "vote", "meeting", id] as const,
  freeze: (id: string) => ["stewardiq", "vote", "freeze", id] as const,
  document: (id: string) => ["stewardiq", "vote", "document", id] as const,
  version: ["stewardiq", "vote", "guidelines-version"] as const,
  check: (meeting: string | null, source: string) => ["stewardiq", "vote", "check", meeting, source] as const,
  readiness: ["stewardiq", "vote", "readiness"] as const,
  significant: ["stewardiq", "vote", "significant"] as const,
  providers: ["stewardiq", "vote", "providers"] as const,
  gaps: (id: string) => ["stewardiq", "vote", "gaps", id] as const,
  dossier: (itemId: string) => ["stewardiq", "vote", "dossier", itemId] as const,
  analysis: (itemId: string) => ["stewardiq", "vote", "analysis", itemId] as const,
  backtests: (version: number) => ["stewardiq", "vote", "backtests", version] as const,
  backtest: (id: string) => ["stewardiq", "vote", "backtest", id] as const,
  npx: ["stewardiq", "vote", "npx"] as const,
  audit: ["stewardiq", "vote", "audit"] as const,
  policy: ["stewardiq", "vote", "policy"] as const,
  split: (meeting: string) => ["stewardiq", "vote", "split", meeting] as const,
  splitSummary: ["stewardiq", "vote", "split-summary"] as const,
  mandates: ["stewardiq", "vote", "mandates"] as const,
  rules: (mandate: string) => ["stewardiq", "vote", "rules", mandate] as const,
};

const POLICY = { params: { path: { policy_id: "voting_guidelines" } } };

/** One position of the guidelines, as the policy routes store it. */
export type Position = { issue_id: string; action: string; vote_target: string; parameters: Record<string, unknown>; rationale: string };
export type Guidelines = { positions: Position[]; rules?: Rule[]; tests?: RuleTest[] };
export type Leaf = { fact: string; op: string; value?: unknown };
export type Condition = Leaf | { all: Condition[] } | { any: Condition[] };
/** One rule of a version's `rules`; the engine's rule format (arp/stewardship/voting_rules_check.py). */
export type Rule = {
  rule_id: string; issue_id: string; level: string; kinds: string[]; roles?: string[]; markets?: string[]; sectors?: string[];
  valid_from?: string | null; valid_to?: string | null; when?: Condition | null; fires_if?: Condition | null;
  result?: string | null; on_missing?: string; overrides?: string[]; rationale?: string;
};
export type RuleTest = { rule_id: string; name: string; facts: Record<string, unknown>; market?: string; sector?: string; roles?: string[]; expect: string };
export type RulesCheck = S["RulesCheck"];
export type Backtest = S["Backtest"];
export type BacktestBlock = S["BacktestBlock"];
export type BacktestChange = S["BacktestChange"];
export type FactEntry = S["FactEntry"];
export type Dossier = S["Dossier"];
export type Analysis = S["Analysis"];
export type PolicyState = {
  active_version: number;
  active: Guidelines;
  versions: { version: number; note: string; created_by: string; created_at: string | null }[];
  activations: { version: number; approved_by: string; approved_at: string }[];
};

const policyVersion = (version: number) =>
  typedApi.GET("/api/stewardship/policies/{policy_id}/versions/{version}", { params: { path: { policy_id: "voting_guidelines", version } } }).then((r) => unwrap(r) as unknown as Guidelines);

export const votesApi = {
  meetings: () => typedApi.GET("/api/stewardship/voting/meetings", { params: { query: { status: "open" } } }).then((r) => unwrap(r)),
  meeting: (id: string) => typedApi.GET("/api/stewardship/voting/meetings/{meeting_id}", meetingPath(id)).then((r) => unwrap(r)),
  freeze: (id: string) => typedApi.GET("/api/stewardship/voting/meetings/{meeting_id}/freeze", meetingPath(id)).then((r) => unwrap(r)),
  document: (id: string) => typedApi.GET("/api/stewardship/voting/documents/{document_id}", { params: { path: { document_id: id } } }).then((r) => unwrap(r)),
  evaluate: (id: string) => typedApi.POST("/api/stewardship/voting/meetings/{meeting_id}/evaluate", meetingPath(id)).then((r) => unwrap(r)),
  gaps: (id: string) => typedApi.GET("/api/stewardship/voting/meetings/{meeting_id}/gaps", meetingPath(id)).then((r) => unwrap(r)),
  dossier: (itemId: string) => typedApi.GET("/api/stewardship/voting/items/{item_id}/dossier", { params: { path: { item_id: itemId } } }).then((r) => unwrap(r)),
  analysis: (itemId: string) => typedApi.GET("/api/stewardship/voting/items/{item_id}/analysis", { params: { path: { item_id: itemId } } }).then((r) => unwrap(r)),
  writeAnalysis: (itemId: string) => typedApi.POST("/api/stewardship/voting/items/{item_id}/analysis", { params: { path: { item_id: itemId } } }).then((r) => unwrap(r)),
  findGaps: (id: string) => typedApi.POST("/api/stewardship/voting/meetings/{meeting_id}/gaps", meetingPath(id)).then((r) => unwrap(r)),
  lab: (id: string) => typedApi.POST("/api/stewardship/voting/meetings/{meeting_id}/lab", meetingPath(id)).then((r) => unwrap(r)),
  freezeMeeting: (id: string) => typedApi.POST("/api/stewardship/voting/meetings/{meeting_id}/freeze", meetingPath(id)).then((r) => unwrap(r)),
  setDates: (id: string, body: { record_date: string | null; cutoff_at: string | null; market_tz: string | null }) =>
    typedApi.PUT("/api/stewardship/voting/meetings/{meeting_id}/dates", { ...meetingPath(id), body }).then((r) => unwrap(r)),
  approve: (recId: string) => typedApi.POST("/api/stewardship/voting/recommendations/{rec_id}/approve", recPath(recId)).then((r) => unwrap(r)),
  rejectOverride: (recId: string) => typedApi.POST("/api/stewardship/voting/recommendations/{rec_id}/reject-override", recPath(recId)).then((r) => unwrap(r)),
  override: (recId: string, direction: string, reason: string) =>
    typedApi.POST("/api/stewardship/voting/recommendations/{rec_id}/override", { ...recPath(recId), body: { direction, reason } }).then((r) => unwrap(r)),
  check: (meeting: string | null, source = "npx") =>
    typedApi.GET("/api/stewardship/voting/check", { params: { query: { ...(meeting ? { meeting_id: meeting } : {}), source } } }).then((r) => unwrap(r)),
  readiness: () => typedApi.GET("/api/stewardship/voting/readiness").then((r) => unwrap(r)),
  significant: () => typedApi.GET("/api/stewardship/voting/significant-votes.json").then((r) => unwrap(r)),
  providers: () => typedApi.GET("/api/stewardship/voting/providers").then((r) => unwrap(r)),
  npxCoverage: () => typedApi.GET("/api/stewardship/voting/npx-coverage").then((r) => unwrap(r)),
  auditEvents: () => typedApi.GET("/api/stewardship/voting/audit/events", { params: { query: { limit: 50 } } }).then((r) => unwrap(r)),
  verifyAudit: () => typedApi.GET("/api/stewardship/voting/audit/verify").then((r) => unwrap(r)),
  ruleCheck: (issue_id: string, value: number) =>
    typedApi.GET("/api/stewardship/voting/rule-check", { params: { query: { issue_id, value } } }).then((r) => unwrap(r)),
  preview: (content: Guidelines) => typedApi.POST("/api/stewardship/voting/preview", { body: { content } }).then((r) => unwrap(r)),
  proposeClass: (body: { item_id: string; source: string; class: string; reason: string; fact_id: string | null; document_id: string | null; page: number | null }) =>
    typedApi.POST("/api/stewardship/voting/disagreements", { body }).then((r) => unwrap(r)),
  decideClass: (item_id: string, body: { source: string; class: string; reason: string }) =>
    typedApi.POST("/api/stewardship/voting/disagreements/{item_id}/decide", { params: { path: { item_id } }, body }).then((r) => unwrap(r)),
  catalogue: () => typedApi.GET("/api/stewardship/voting/catalogue").then((r) => unwrap(r)),
  policy: () => typedApi.GET("/api/stewardship/policies/{policy_id}", POLICY).then((r) => unwrap(r) as PolicyState),
  saveVersion: (content: Guidelines) =>
    typedApi.POST("/api/stewardship/policies/{policy_id}/versions", { ...POLICY, body: { content, note: "" } }).then((r) => unwrap(r) as { version: number }),
  activate: (version: number) =>
    typedApi.POST("/api/stewardship/policies/{policy_id}/activate", { ...POLICY, body: { version } }).then((r) => unwrap(r)),
  rulesStarter: () => typedApi.GET("/api/stewardship/voting/rules/starter").then((r) => unwrap(r) as unknown as Guidelines),
  rulesFacts: () => typedApi.GET("/api/stewardship/voting/rules/facts").then((r) => unwrap(r)),
  rulesCheck: (content: Guidelines) => typedApi.POST("/api/stewardship/voting/rules/check", { body: { content } }).then((r) => unwrap(r)),
  backtests: (version: number) => typedApi.GET("/api/stewardship/voting/backtests", { params: { query: { version } } }).then((r) => unwrap(r)),
  backtest: (id: string) => typedApi.GET("/api/stewardship/voting/backtests/{backtest_id}", { params: { path: { backtest_id: id } } }).then((r) => unwrap(r)),
  startBacktest: (body: { version: number; baseline_version: number | null; seasons: number[]; vote_source: "npx" | "provider"; provider: string | null }) =>
    typedApi.POST("/api/stewardship/voting/backtests", { body }).then((r) => unwrap(r) as unknown as { backtest_id: string }),
  version: policyVersion,
  /** The newest saved version that has rules (the policy route has no response model), or null. */
  newestWithRules: async (versions: number[]): Promise<{ version: number; content: Guidelines } | null> => {
    for (const version of [...versions].sort((a, b) => b - a)) {
      const content = await policyVersion(version);
      if (content.rules) return { version, content };
    }
    return null;
  },
  split: (id: string) => typedApi.GET("/api/stewardship/voting/meetings/{meeting_id}/split", meetingPath(id)).then((r) => unwrap(r)),
  splitSummary: () => typedApi.GET("/api/stewardship/voting/split-summary").then((r) => unwrap(r)),
  /** The client mandates' ids and labels (no holdings are read for them). */
  mandates: () => typedApi.GET("/api/stewardship/mandates/clients").then((r) => unwrap(r).mandates),
  /** A mandate's client exceptions of the type `voting_override`. */
  votingRules: (mandate_id: string) =>
    typedApi.GET("/api/stewardship/mandates/{mandate_id}/exceptions", { params: { path: { mandate_id } } })
      .then((r) => unwrap(r).exceptions.filter((e) => e.exception_type === "voting_override")),
  addVotingRule: (mandate_id: string, body: { theme: string; vote_direction: string; note: string }) =>
    typedApi.POST("/api/stewardship/mandates/{mandate_id}/exceptions", { params: { path: { mandate_id } }, body: { ...body, exception_type: "voting_override" } }).then((r) => unwrap(r)),
  decideVotingRule: (mandate_id: string, exception_id: string, decision: "adopt" | "decline") =>
    typedApi.POST("/api/stewardship/mandates/{mandate_id}/exceptions/{exception_id}/decision", { params: { path: { mandate_id, exception_id } }, body: { decision } }).then((r) => unwrap(r)),
  /** The text of a voting export, fetched with the signed-in token. */
  exportText: async (path: "export.csv" | "export-split.csv" | "significant-votes.json", meeting?: string): Promise<string> => {
    const { data, response } = await (path === "significant-votes.json"
      ? typedApi.GET("/api/stewardship/voting/significant-votes.json", { parseAs: "text" })
      : typedApi.GET(`/api/stewardship/voting/${path}`, { params: { query: { meeting_id: meeting ?? "" } }, parseAs: "text" }));
    if (!response.ok) throw new Error(`${response.status}: export failed`);
    return data ?? "";
  },
  /** The active version of the house voting guidelines (the policy route has no response model). */
  guidelinesVersion: () =>
    typedApi
      .GET("/api/stewardship/policies/{policy_id}", { params: { path: { policy_id: "voting_guidelines" } } })
      .then((r) => (unwrap(r) as { active_version: number }).active_version),
};

/** The error's server detail without the `403: ` prefix `unwrap` adds. */
export const errorDetail = (e: unknown) => (e instanceof Error ? e.message : String(e)).replace(/^\d{3}: /, "");

// --- Dates (UTC, as the spec words them) ---------------------------------------------------------------------------

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** `14 May 2025` (UTC). */
export function dateText(iso: string): string {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

/** `14 May 2025, 09:30` (UTC). */
export function dateTimeText(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${dateText(iso)}, ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
}

/** The value of a datetime-local input (UTC) for a stored timestamp. */
export const localInput = (iso: string | null): string => (iso ? new Date(iso).toISOString().slice(0, 16) : "");

/** "Record date <d Mon yyyy> · cutoff <d Mon yyyy, HH:mm> UTC · ready by <d Mon yyyy, HH:mm> UTC"; a missing date reads "not set" and no cutoff leaves out "ready by". */
export function datesLine(m: Pick<MeetingDetail, "record_date" | "cutoff_at" | "ready_by">): string {
  const parts = [m.record_date ? `Record date ${dateText(m.record_date)}` : "Record date not set"];
  parts.push(m.cutoff_at ? `cutoff ${dateTimeText(m.cutoff_at)} UTC` : "cutoff not set");
  if (m.cutoff_at && m.ready_by) parts.push(`ready by ${dateTimeText(m.ready_by)} UTC`);
  return parts.join(" · ");
}

/** "Frozen <d Mon yyyy, HH:mm> UTC by <id> · SHA-256 <first 4>…<last 4>". */
export const frozenLine = (f: Pick<FreezeDetail, "frozen_at" | "frozen_by" | "sha256">): string =>
  `Frozen ${dateTimeText(f.frozen_at)} UTC by ${f.frozen_by} · SHA-256 ${f.sha256.slice(0, 4)}…${f.sha256.slice(-4)}`;

// --- Facts and benchmarks ------------------------------------------------------------------------------------------

const ORDINALS: Record<number, string> = { 1: "st", 2: "nd", 3: "rd" };
/** 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st. */
export function ordinal(n: number): string {
  const teen = n % 100 >= 11 && n % 100 <= 13;
  return `${n}${teen ? "th" : (ORDINALS[n % 10] ?? "th")}`;
}

/** The unit of a fact by its key suffix; ratio and percentile keys have none. */
const unitOf = (key: string): string => (key.endsWith("_pct") ? "%" : key.endsWith("_years") ? "years" : "");

const num = (v: number) => String(Math.round(v * 100) / 100);
export const withUnit = (v: number, key: string) => [num(v), unitOf(key)].filter(Boolean).join(" ");

export function factValue(f: Pick<MeetingFact, "value_num" | "value_bool" | "value_text" | "fact_key">): string {
  if (f.value_num != null) return withUnit(f.value_num, f.fact_key);
  if (f.value_bool != null) return f.value_bool ? "yes" : "no";
  return f.value_text ?? "";
}

/** A company-level number (no director) is benchmarked against sector peers. */
export const isCompanyNumber = (f: MeetingFact): boolean => f.director_name == null && f.value_num != null;

/** "45 % · sector median 65 % · 17th percentile", or "Too few peers" without a benchmark. */
export function benchmarkText(f: MeetingFact): string {
  const b = f.benchmark;
  if (!b) return "Too few peers";
  return `${withUnit(b.value, f.fact_key)} · sector median ${withUnit(b.median, f.fact_key)} · ${ordinal(b.percentile)} percentile`;
}

/** The label of a fact: its key, with the director for a director fact. */
export const factLabel = (f: Pick<MeetingFact, "fact_key" | "director_name">): string => (f.director_name ? `${f.fact_key} · ${f.director_name}` : f.fact_key);

// --- Items ---------------------------------------------------------------------------------------------------------

export type ItemTab = "needs" | "significant" | "split" | "against" | "refer" | "all";
export const ITEM_TABS: [ItemTab, string][] = [["needs", "Needs you"], ["significant", "Significant"], ["split", "Split"], ["against", "Against"], ["refer", "Refer"], ["all", "All"]];

const OPEN = new Set(["evaluated", "refer", "override_requested"]);
/** An item waits on a person while it has no recommendation or its recommendation is not approved. */
export const needsYou = (i: MeetingItem): boolean => !i.recommendation || OPEN.has(i.recommendation.status);

/** The ids of the items whose direction differs between the house and at least one client mandate. */
export const splitIds = (m: SplitMatrix): string[] => m.items.filter((i) => Object.values(i.directions).some((d) => d !== i.house)).map((i) => i.item_id);

export function inTab(i: MeetingItem, tab: ItemTab, significant: ReadonlySet<string> = new Set(), split: ReadonlySet<string> = new Set()): boolean {
  const r = i.recommendation;
  if (tab === "needs") return needsYou(i);
  if (tab === "significant") return significant.has(i.item_id);
  if (tab === "split") return split.has(i.item_id);
  if (tab === "against") return r?.final_direction === "against";
  if (tab === "refer") return r?.status === "refer";
  return true;
}

/** The engine's own entries, not positions of the guidelines: the pilot's scope and the closing decision of a version with rules. */
const PILOT = "pilot.scope";
const DECISION = "engine.decision";
export const positions = (r: Recommendation): TraceEntry[] => r.trace.filter((t) => t.issue_id !== PILOT && t.issue_id !== DECISION);
/** Why the engine reached the direction (a version with rules only). */
export const decisionReason = (r: Recommendation): string | null => r.trace.find((t) => t.issue_id === DECISION)?.reason ?? null;
/** The rule behind an entry, else its position. */
export const entryKey = (t: TraceEntry): string => t.rule_id ?? t.issue_id;
export const outsidePilot = (r: Recommendation): boolean => r.trace.some((t) => t.issue_id === PILOT);
/** The positions behind the direction, as `deciding_issue_ids` in the CSV: live entries that are not defaults and gave the policy direction. */
export const firedIds = (r: Recommendation): string[] => {
  const decides = (t: TraceEntry) => (t.level == null ? t.outcome === "fired" : (t.outcome === "fired" || t.outcome === "undisclosed") && t.level !== "default" && t.result === r.policy_direction);
  return [...new Set(r.trace.filter(decides).map((t) => t.issue_id))];
};
export const notChecked = (r: Recommendation): string[] => r.trace.filter((t) => t.outcome === "not_checked").map((t) => t.issue_id);

export type Actions = { approve: boolean; reject: boolean; override: boolean; note: string | null };

/** What the signed-in user may do with a recommendation, and the sentence that says why not (viewers see neither). */
export function actionsFor(r: Recommendation, me: Me | null): Actions {
  const none: Actions = { approve: false, reject: false, override: false, note: null };
  if (!me || me.role === "viewer" || r.status === "approved") return none;
  const out = { ...none, override: true };
  if (r.status === "refer") return { ...out, note: "Refer needs an override first" };
  const approver = me.role === "approver";
  const author = [r.evaluated_by, r.override_by].includes(me.user_id);
  out.reject = r.status === "override_requested" && approver && r.override_by !== me.user_id;
  if (!approver) return { ...out, note: "Approve needs an approver." };
  if (author) return { ...out, note: `Approve needs an approver other than ${me.user_id}.` };
  return { ...out, approve: true };
}

/** The words of a recommendation: its direction, or what it waits for. */
export function directionWord(r: Recommendation | null): { word: string; amber: boolean; ring: boolean; check: boolean } {
  if (!r) return { word: "Not evaluated", amber: false, ring: false, check: false };
  if (r.status === "approved") return { word: `Approved · ${r.final_direction}`, amber: false, ring: false, check: true };
  if (r.status === "override_requested") return { word: "Override requested", amber: true, ring: false, check: false };
  if (r.final_direction === "refer") return { word: "refer", amber: true, ring: false, check: false };
  return { word: r.final_direction, amber: false, ring: r.final_direction === "for", check: false };
}

/** A few words of the document page around a quote, with the quote cut out for a `mark`. */
export function around(text: string, quote: string, span = 240): { before: string; hit: string; after: string } | null {
  const at = quote ? text.indexOf(quote) : -1;
  if (at < 0) return null;
  return { before: text.slice(Math.max(0, at - span), at), hit: quote, after: text.slice(at + quote.length, at + quote.length + span) };
}

// --- Downloads and numbers -----------------------------------------------------------------------------------------

/** Hand a text to the browser as a file download. */
export function saveText(text: string, type: string, name: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Open a text in a new tab. */
export function openText(text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  window.open(url, "_blank");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** A percentage with the one decimal the server sends: 66.7, 100. */
export const pct = (v: number): string => String(Math.round(v * 10) / 10);

export const CLASSES: [string, string][] = [["factual_error", "Factual error"], ["policy_difference", "Policy difference"], ["timing", "Timing"], ["judgment", "Judgment"]];
