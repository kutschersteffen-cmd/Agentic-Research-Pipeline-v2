import type { RatingSummary } from "./ratingBoard";
import { ITEM_KIND_LABEL, flaggedReasons } from "./reviewKeys";
import { reasonSentence } from "./routeReasons";
import { runTitle } from "./runningNow";
import type { ReviewItem, ReviewItemKind, RunManifest } from "../types";

// The Inbox: everything that waits for a person, one row each. Classification, Document and Rating rows are decided in the
// panel; Fields (the extracted values of one run), Runs (failed) and Stewardship rows open the page that decides them.

export type InboxKind = "Classification" | "Document" | "Rating" | "Action" | "Fields" | "Runs" | "Stewardship";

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
  /** Unique over all sources: `<run>/<item key>`, `rating/<id>/<version>`, or `action/<id>`. */
  key: string;
  kind: InboxKind;
  /** What it is, who or what it is about, and why it waits. */
  item: string;
  subject: string;
  why: string;
  /** ISO time the wait began, null when the source does not say. */
  since: string | null;
  review?: ReviewItem;
  rating?: { id: string; version: number };
  action?: OntologyActionReceipt;
  /** The address that opens this row: the Inbox with the row chosen, or (no `review`, no `rating`) the page that decides it. */
  href: string;
};

/** A row decided in the Inbox's panel. */
export const inPanel = (r: InboxRow): boolean => !!(r.review || r.rating || r.action);

const named = (i: ReviewItem): string => {
  const { name } = i.payload;
  return typeof name === "string" && name ? name : i.item_key.split(":").map((p) => p.replace(/_/g, " ")).join(" · ");
};

function rowOfItem(i: ReviewItem, created: Map<string, string>): InboxRow | null {
  const kind = CLASSIFICATION.includes(i.kind) ? "Classification" : DOCUMENT.includes(i.kind) ? "Document" : null;
  if (!kind) return null;
  const code = flaggedReasons(i.payload).find((r) => !r.startsWith("check:"));
  const key = `${i.run_id}/${i.item_key}`;
  return {
    key, kind, review: i, item: ITEM_KIND_LABEL[i.kind], subject: named(i),
    why: code ? reasonSentence(code).replace(/\.$/, "") : ITEM_KIND_LABEL[i.kind],
    since: created.get(i.run_id) ?? null,
    href: `#/inbox?item=${encodeURIComponent(key)}`,
  };
}

const rowOfRating = (r: RatingSummary, version: number): InboxRow => ({
  key: `rating/${r.id}/${version}`, kind: "Rating", rating: { id: r.id, version }, item: `${r.name} v${version}`, subject: r.name,
  why: "Draft version waits for ratification", since: null, href: `#/inbox?rating=${encodeURIComponent(`${r.id}/${version}`)}`,
});

const rowOfAction = (a: OntologyActionReceipt): InboxRow => ({
  key: `action/${a.action_id}`, kind: "Action", action: a, item: a.action_kind.replace(/^propose_/, "").replace(/_/g, " "),
  subject: `${a.target_entity_kind} ${a.target_entity_id}`, why: a.rationale, since: a.proposed_at, href: `#/inbox?action=${encodeURIComponent(a.action_id)}`,
});

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The rows that open a page: one per run with open values or conflicts, one per run that failed in the last 7 days, one for
 * StewardIQ's second-person items. */
function pageRows(items: ReviewItem[], runs: RunManifest[], second: number, now: number): InboxRow[] {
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
    ? [{ key: "stewardship", kind: "Stewardship", item: `StewardIQ Review: ${plural(second, "item", "items")} for a second person`, subject: "—", why: "Waiting for a second person", since: null, href: "#/stewardship/review" }]
    : [];
  return [...fields, ...failed, ...steward];
}

/** The Inbox rows: the classification and document items of every run, every draft rating version, pending ontology action proposals, then the rows that open a
 * page (values per run, failed runs, StewardIQ's second-person items). An item that waits for a second reviewer is still
 * listed (the backend refuses a double decision). */
export function inboxRows(
  items: ReviewItem[], ratings: RatingSummary[], runs: RunManifest[], actions: OntologyActionReceipt[] = [], second = 0, now: number = Date.now(),
): InboxRow[] {
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const fromItems = items.flatMap((i) => rowOfItem(i, created) ?? []);
  const fromRatings = ratings.flatMap((r) => r.versions.filter((v) => v.status === "draft").map((v) => rowOfRating(r, v.version)));
  const fromActions = actions.filter((a) => a.status === "PENDING_APPROVAL").map(rowOfAction);
  return [...fromItems, ...fromRatings, ...fromActions, ...pageRows(items, runs, second, now)];
}

/** How many rows of each kind `inboxRows` would return, from the review summary instead of the items: the classification and document
 * items, one Fields row per run with an open value, the draft ratings, the pending actions, the runs that failed in the last 7 days
 * and StewardIQ's one row. All seven kinds are present, 0 included. */
export function inboxCountByKind(
  summary: { by_kind: Record<string, number>; value_runs: string[] }, ratings: RatingSummary[], runs: RunManifest[], actions: OntologyActionReceipt[] = [], second = 0, now: number = Date.now(),
): Record<InboxKind, number> {
  const ofKinds = (kinds: ReviewItemKind[]) => kinds.reduce((n, k) => n + (summary.by_kind[k] ?? 0), 0);
  return {
    Fields: summary.value_runs.length,
    Classification: ofKinds(CLASSIFICATION),
    Document: ofKinds(DOCUMENT),
    Rating: ratings.reduce((n, r) => n + r.versions.filter((v) => v.status === "draft").length, 0),
    Action: actions.filter((a) => a.status === "PENDING_APPROVAL").length,
    Runs: runs.filter((r) => r.status === "failed" && now - new Date(r.created_at).getTime() <= WEEK_MS).length,
    Stewardship: second > 0 ? 1 : 0,
  };
}

/** How many rows `inboxRows` would return: the sum of `inboxCountByKind`. */
export function inboxCount(
  summary: { by_kind: Record<string, number>; value_runs: string[] }, ratings: RatingSummary[], runs: RunManifest[], actions: OntologyActionReceipt[] = [], second = 0, now: number = Date.now(),
): number {
  return Object.values(inboxCountByKind(summary, ratings, runs, actions, second, now)).reduce((n, c) => n + c, 0);
}

const MINUTE = 60_000;
/** `5 min`, `3 h` or `2 d` since `iso`; `—` when there is none or it is in the future. */
export function age(iso: string | null, now: Date = new Date()): string {
  const ms = iso ? now.getTime() - new Date(iso).getTime() : NaN;
  if (!(ms >= 0)) return "—";
  const m = Math.floor(ms / MINUTE);
  return m < 60 ? `${m} min` : m < 24 * 60 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / (24 * 60))} d`;
}
