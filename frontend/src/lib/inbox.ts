import type { RatingSummary } from "./ratingBoard";
import { ITEM_KIND_LABEL, flaggedReasons } from "./reviewKeys";
import { reasonSentence } from "./routeReasons";
import type { ReviewItem, ReviewItemKind } from "../types";

// The Inbox (spec research-workbench, slice 2): the decisions that belong to no workspace page, one row each.

export type InboxKind = "Classification" | "Document" | "Rating" | "Action";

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
  /** The address that opens this row on the Inbox. */
  href: string;
};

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
  key: `action/${a.action_id}`,
  kind: "Action",
  action: a,
  item: a.action_kind.replace(/^propose_/, "").replace(/_/g, " "),
  subject: `${a.target_entity_kind} ${a.target_entity_id}`,
  why: a.rationale,
  since: a.proposed_at,
  href: `#/inbox?action=${encodeURIComponent(a.action_id)}`,
});

/** The Inbox rows: the classification and document items of every run, every draft rating version, and any pending
 * ontology action proposals. Items of kind `value` and `conflict` belong to Argus Review. */
export function inboxRows(
  items: ReviewItem[],
  ratings: RatingSummary[],
  runs: { run_id: string; created_at: string }[],
  actions: OntologyActionReceipt[] = [],
): InboxRow[] {
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const fromItems = items.flatMap((i) => rowOfItem(i, created) ?? []);
  const fromRatings = ratings.flatMap((r) => r.versions.filter((v) => v.status === "draft").map((v) => rowOfRating(r, v.version)));
  const fromActions = actions.filter((a) => a.status === "PENDING_APPROVAL").map(rowOfAction);
  return [...fromItems, ...fromRatings, ...fromActions];
}

/** The open values and conflicts: what Home's `Values` row counts. */
export const openValues = (items: ReviewItem[]): number => items.filter((i) => i.kind === "value" || i.kind === "conflict").length;

const MINUTE = 60_000;
/** `5 min`, `3 h` or `2 d` since `iso`; `—` when there is none or it is in the future. */
export function age(iso: string | null, now: Date = new Date()): string {
  const ms = iso ? now.getTime() - new Date(iso).getTime() : NaN;
  if (!(ms >= 0)) return "—";
  const m = Math.floor(ms / MINUTE);
  return m < 60 ? `${m} min` : m < 24 * 60 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / (24 * 60))} d`;
}

/** `Good morning` before 12, `Good afternoon` before 18, else `Good evening`, by the local hour. */
export const greeting = (now: Date = new Date()): string => `Good ${now.getHours() < 12 ? "morning" : now.getHours() < 18 ? "afternoon" : "evening"}`;
