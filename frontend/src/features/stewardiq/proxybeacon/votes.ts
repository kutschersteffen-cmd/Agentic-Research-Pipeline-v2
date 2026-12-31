import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { storing } from "../../../lib/storing";

// ProxyBeacon (spec stewardiq-stewardos, slice 3): the voting routes and what the board derives from them.

export type MeetingRow = S["MeetingRow"];
export type MeetingDetail = S["MeetingDetail"];
export type MeetingItem = S["MeetingItem"];
export type MeetingFact = S["MeetingFact"];
export type Recommendation = S["Recommendation"];
export type TraceEntry = S["TraceEntry"];
export type CheckResult = S["CheckResult"];
export type SplitMatrix = S["SplitMatrix"];
export type ClientException = S["ClientException"];

const meetingPath = (meeting_id: string) => ({ params: { path: { meeting_id } } });
const recPath = (rec_id: string) => ({ params: { path: { rec_id } } });

/** The states of a search or an analysis that has not ended. */
export const IN_FLIGHT = ["queued", "running"];

export const voteKeys = {
  meetings: ["stewardiq", "vote", "meetings"] as const,
  meeting: (id: string) => ["stewardiq", "vote", "meeting", id] as const,
  document: (id: string) => ["stewardiq", "vote", "document", id] as const,
  providers: ["stewardiq", "vote", "providers"] as const,
  gaps: (id: string) => ["stewardiq", "vote", "gaps", id] as const,
  analysis: (itemId: string) => ["stewardiq", "vote", "analysis", itemId] as const,
  backtests: (version: number) => ["stewardiq", "vote", "backtests", version] as const,
  backtest: (id: string) => ["stewardiq", "vote", "backtest", id] as const,
  policy: ["stewardiq", "vote", "policy"] as const,
  split: (meeting: string) => ["stewardiq", "vote", "split", meeting] as const,
  splitSummary: ["stewardiq", "vote", "split-summary"] as const,
  mandates: ["stewardiq", "vote", "mandates"] as const,
  rules: (mandate: string) => ["stewardiq", "vote", "rules", mandate] as const,
};

const POLICY = { params: { path: { policy_id: "voting_guidelines" } } };

/** One position of the guidelines, as the policy routes store it. */
export type Position = { issue_id: string; action: string; vote_target: string; parameters: Record<string, unknown>; rationale: string; required?: boolean; group?: string };
export type Guidelines = { name?: string; description?: string; positions: Position[]; rules?: Rule[]; tests?: RuleTest[]; criteria?: unknown[] };
export type Leaf = { fact: string; op: string; value?: unknown };
export type Condition = Leaf | { all: Condition[] } | { any: Condition[] };
/** One rule of a version's `rules`; the engine's rule format (arp/stewardship/voting_rules_check.py). */
export type Rule = {
  rule_id: string; issue_id: string; level: string; kinds: string[]; roles?: string[]; markets?: string[]; sectors?: string[];
  valid_from?: string | null; valid_to?: string | null; when?: Condition | null; fires_if?: Condition | null;
  result?: string | null; on_missing?: string; overrides?: string[]; rationale?: string;
  unless?: Condition | null; enabled?: boolean; name?: string; responsible?: Responsible;
};
/** The person a rule holds accountable: the chair or all members of the committee a proxy statement names for a topic. */
export type Responsible = { topic: string; members?: "chair" | "all"; if_unknown?: string; if_not_up?: string };
export type RuleTest = { rule_id: string; name: string; facts: Record<string, unknown>; market?: string; sector?: string; roles?: string[]; expect: string };
export type RulesCheck = S["RulesCheck"];
export type Backtest = S["Backtest"];
export type BacktestBlock = S["BacktestBlock"];
export type BacktestChange = S["BacktestChange"];
export type FactEntry = S["FactEntry"];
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
  document: (id: string) => typedApi.GET("/api/stewardship/voting/documents/{document_id}", { params: { path: { document_id: id } } }).then((r) => unwrap(r)),
  evaluate: (id: string) => typedApi.POST("/api/stewardship/voting/meetings/{meeting_id}/evaluate", meetingPath(id)).then((r) => unwrap(r)),
  gaps: (id: string) => typedApi.GET("/api/stewardship/voting/meetings/{meeting_id}/gaps", meetingPath(id)).then((r) => unwrap(r)),
  findGaps: (id: string) => typedApi.POST("/api/stewardship/voting/meetings/{meeting_id}/gaps", meetingPath(id)).then((r) => unwrap(r)),
  analysis: (itemId: string) => typedApi.GET("/api/stewardship/voting/items/{item_id}/analysis", { params: { path: { item_id: itemId } } }).then((r) => unwrap(r)),
  writeAnalysis: (itemId: string) => typedApi.POST("/api/stewardship/voting/items/{item_id}/analysis", { params: { path: { item_id: itemId } } }).then((r) => unwrap(r)),
  approve: (recId: string) => storing(() => typedApi.POST("/api/stewardship/voting/recommendations/{rec_id}/approve", recPath(recId)).then((r) => unwrap(r))),
  rejectOverride: (recId: string) => storing(() => typedApi.POST("/api/stewardship/voting/recommendations/{rec_id}/reject-override", recPath(recId)).then((r) => unwrap(r))),
  providers: () => typedApi.GET("/api/stewardship/voting/providers").then((r) => unwrap(r)),
  ruleCheck: (issue_id: string, value: number) =>
    typedApi.GET("/api/stewardship/voting/rule-check", { params: { query: { issue_id, value } } }).then((r) => unwrap(r)),
  preview: (content: Guidelines) => typedApi.POST("/api/stewardship/voting/preview", { body: { content } }).then((r) => unwrap(r)),
  catalogue: () => typedApi.GET("/api/stewardship/voting/catalogue").then((r) => unwrap(r)),
  policy: () => typedApi.GET("/api/stewardship/policies/{policy_id}", POLICY).then((r) => unwrap(r) as PolicyState),
  saveVersion: (content: Guidelines) =>
    storing(() => typedApi.POST("/api/stewardship/policies/{policy_id}/versions", { ...POLICY, body: { content, note: "" } }).then((r) => unwrap(r) as { version: number })),
  activate: (version: number) =>
    storing(() => typedApi.POST("/api/stewardship/policies/{policy_id}/activate", { ...POLICY, body: { version } }).then((r) => unwrap(r))),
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
    storing(() => typedApi.POST("/api/stewardship/mandates/{mandate_id}/exceptions", { params: { path: { mandate_id } }, body: { ...body, exception_type: "voting_override" } }).then((r) => unwrap(r))),
  decideVotingRule: (mandate_id: string, exception_id: string, decision: "adopt" | "decline") =>
    storing(() => typedApi.POST("/api/stewardship/mandates/{mandate_id}/exceptions/{exception_id}/decision", { params: { path: { mandate_id, exception_id } }, body: { decision } }).then((r) => unwrap(r))),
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

// --- Items ---------------------------------------------------------------------------------------------------------

const OPEN = new Set(["evaluated", "refer", "override_requested"]);
/** An item waits on a person while it has no recommendation or its recommendation is not approved. */
export const needsYou = (i: MeetingItem): boolean => !i.recommendation || OPEN.has(i.recommendation.status);

/** The engine's own entries, not positions of the guidelines: the pilot's scope and the closing decision of a version with rules. */
const PILOT = "pilot.scope";
const DECISION = "engine.decision";
export const positions = (r: Recommendation): TraceEntry[] => r.trace.filter((t) => t.issue_id !== PILOT && t.issue_id !== DECISION);
export type Actions = { approve: boolean; reject: boolean; override: boolean; note: string | null };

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

/** A percentage with the one decimal the server sends: 66.7, 100. */
export const pct = (v: number): string => String(Math.round(v * 10) / 10);

export const CLASSES: [string, string][] = [["factual_error", "Factual error"], ["policy_difference", "Policy difference"], ["timing", "Timing"], ["judgment", "Judgment"]];
