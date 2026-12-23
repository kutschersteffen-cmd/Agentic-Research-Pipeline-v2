import { ITEM_KIND_LABEL, flaggedReasons } from "./reviewKeys";
import { reasonSentence } from "./routeReasons";
import { runTitle } from "./runningNow";
import type { ReviewItem, ReviewItemKind, RunManifest } from "../types";

// The Inbox: everything that waits for a person, one row each. Classification, Document and Action rows are decided in the
// panel; Fields (the extracted values of one run), Runs (failed) and Stewardship rows open the page that decides them.

export type InboxKind = "Classification" | "Document" | "Action" | "Fields" | "Runs" | "Stewardship";

export type OntologyActionReceipt = {
  action_id: string;
  action_kind: string;
  status: "PENDING_APPROVAL" | "APPROVED" | "REJECTED" | "EXECUTED" | "FAILED";
  target_entity_kind: string;
  target_entity_id: string;
  company_id: string | null;
  rationale: string;
  payload: Record<string, unknown>;
  evidence_ids?: string[];
  skill_id?: string | null;
  proposed_by: string;
  proposed_at: string;
  decided_by?: string | null;
  decided_at?: string | null;
  decision_note?: string | null;
};

const WEEK_MS = 7 * 24 * 3600 * 1000;

const CLASSIFICATION: ReviewItemKind[] = ["sector_code", "identity", "security", "barrier_cell", "other"];
const DOCUMENT: ReviewItemKind[] = ["quarantined_document", "discovered_document", "no_documents", "restatement_candidate"];

export type InboxRow = {
  /** Unique over all sources: `<run>/<item key>`, or `action/<id>`. */
  key: string;
  kind: InboxKind;
  /** What it is, who or what it is about, and why it waits. */
  item: string;
  subject: string;
  why: string;
  /** ISO time the wait began, null when the source does not say. */
  since: string | null;
  review?: ReviewItem;
  action?: OntologyActionReceipt;
  /** The address that opens this row: the Inbox with the row chosen, or (no `review`, no `action`) the page that decides it. */
  href: string;
};

/** A row decided in the Inbox's panel. */
export const inPanel = (r: InboxRow): boolean => !!(r.review || r.action);

const named = (i: ReviewItem): string => {
  const { name } = i.payload;
  return typeof name === "string" && name ? name : i.item_key.split(":").map((p) => p.replace(/_/g, " ")).join(" · ");
};

/** What a theme run proposes for a company: `Proposed: include, exposure significant, confidence 85 %`; null for any other item. */
function proposal({ verdict, exposure_estimate, confidence }: Record<string, unknown>): string | null {
  if (typeof verdict !== "string") return null;
  const exposure = typeof exposure_estimate === "string" ? `, exposure ${exposure_estimate.replace(/_/g, " ")}` : "";
  return `Proposed: ${verdict}${exposure}${typeof confidence === "number" ? `, confidence ${Math.round(confidence * 100)} %` : ""}`;
}

function rowOfItem(i: ReviewItem, created: Map<string, string>): InboxRow | null {
  const kind = CLASSIFICATION.includes(i.kind) ? "Classification" : DOCUMENT.includes(i.kind) ? "Document" : null;
  if (!kind) return null;
  const code = flaggedReasons(i.payload).find((r) => !r.startsWith("check:"));
  const key = `${i.run_id}/${i.item_key}`;
  const { activity_name } = i.payload;
  return {
    key, kind, review: i, item: typeof activity_name === "string" ? activity_name : ITEM_KIND_LABEL[i.kind], subject: named(i),
    why: code ? reasonSentence(code).replace(/\.$/, "") : proposal(i.payload) ?? ITEM_KIND_LABEL[i.kind],
    since: created.get(i.run_id) ?? null,
    href: `#/inbox?item=${encodeURIComponent(key)}`,
  };
}

const rowOfAction = (a: OntologyActionReceipt): InboxRow => ({
  key: `action/${a.action_id}`, kind: "Action", action: a, item: a.action_kind.replace(/^propose_/, "").replace(/_/g, " "),
  subject: `${a.target_entity_kind} ${a.target_entity_id}`, why: a.rationale, since: a.proposed_at, href: `#/inbox?action=${encodeURIComponent(a.action_id)}`,
});

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The rows that open a page: one per run with open values or conflicts, one per run that failed in the last 7 days, one for
 * StewardIQ's second-person items. */
function pageRows(items: ReviewItem[], runs: RunManifest[], second: number, now: number, approvesOwn: boolean): InboxRow[] {
  const byRun = new Map<string, RunManifest>(runs.map((r) => [r.run_id, r]));
  const counts = new Map<string, number>();
  for (const i of items) if (i.kind === "value" || i.kind === "conflict") counts.set(i.run_id, (counts.get(i.run_id) ?? 0) + 1);
  const fields = [...counts].map(([runId, n]): InboxRow => {
    const run = byRun.get(runId);
    return {
      key: `fields/${runId}`, kind: "Fields", item: `${plural(n, "extracted value", "extracted values")}`, subject: run ? runTitle(run).text : runId,
      why: "Flagged for a decision", since: run?.created_at ?? null, href: `#/argus/review/${encodeURIComponent(runId)}`,
    };
  });
  const failed = runs.filter((r) => r.status === "failed" && now - new Date(r.created_at).getTime() <= WEEK_MS).map((r): InboxRow => ({
    key: `run/${r.run_id}`, kind: "Runs", item: runTitle(r).text, subject: "—", why: r.error ?? "The run failed", since: r.created_at, href: runTitle(r).href,
  }));
  const steward: InboxRow[] = second > 0
    ? [{ key: "stewardship", kind: "Stewardship", item: `StewardIQ Review: ${plural(second, "item", "items")} for ${approvesOwn ? "you" : "a second person"}`, subject: "—", why: approvesOwn ? "Waiting for your approval" : "Waiting for a second person", since: null, href: "#/stewardship/review" }]
    : [];
  return [...fields, ...failed, ...steward];
}

/** The Inbox rows: the classification and document items of every run, pending ontology action proposals, then the rows that open a
 * page (values per run, failed runs, StewardIQ's second-person items). An item that waits for a second reviewer is still
 * listed (the backend refuses a double decision). */
export function inboxRows(
  items: ReviewItem[], runs: RunManifest[], actions: OntologyActionReceipt[] = [], second = 0, now: number = Date.now(), approvesOwn = false,
): InboxRow[] {
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const fromItems = items.flatMap((i) => rowOfItem(i, created) ?? []);
  const fromActions = actions.filter((a) => a.status === "PENDING_APPROVAL").map(rowOfAction);
  return [...fromItems, ...fromActions, ...pageRows(items, runs, second, now, approvesOwn)];
}

/** How many rows of each kind `inboxRows` would return, from the review summary instead of the items: the classification and document
 * items, one Fields row per run with an open value, the pending actions, the runs that failed in the last 7 days
 * and StewardIQ's one row. All six kinds are present, 0 included. */
export function inboxCountByKind(
  summary: { by_kind: Record<string, number>; value_runs: string[] }, runs: RunManifest[], actions: OntologyActionReceipt[] = [], second = 0, now: number = Date.now(),
): Record<InboxKind, number> {
  const ofKinds = (kinds: ReviewItemKind[]) => kinds.reduce((n, k) => n + (summary.by_kind[k] ?? 0), 0);
  return {
    Fields: summary.value_runs.length,
    Classification: ofKinds(CLASSIFICATION),
    Document: ofKinds(DOCUMENT),
    Action: actions.filter((a) => a.status === "PENDING_APPROVAL").length,
    Runs: runs.filter((r) => r.status === "failed" && now - new Date(r.created_at).getTime() <= WEEK_MS).length,
    Stewardship: second > 0 ? 1 : 0,
  };
}

/** How many rows `inboxRows` would return: the sum of `inboxCountByKind`. */
export function inboxCount(
  summary: { by_kind: Record<string, number>; value_runs: string[] }, runs: RunManifest[], actions: OntologyActionReceipt[] = [], second = 0, now: number = Date.now(),
): number {
  return Object.values(inboxCountByKind(summary, runs, actions, second, now)).reduce((n, c) => n + c, 0);
}

const MINUTE = 60_000;
/** `5 min`, `3 h` or `2 d` since `iso`; `—` when there is none or it is in the future. */
export function age(iso: string | null, now: Date = new Date()): string {
  const ms = iso ? now.getTime() - new Date(iso).getTime() : NaN;
  if (!(ms >= 0)) return "—";
  const m = Math.floor(ms / MINUTE);
  return m < 60 ? `${m} min` : m < 24 * 60 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / (24 * 60))} d`;
}
