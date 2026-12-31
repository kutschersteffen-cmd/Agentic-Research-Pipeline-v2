import { typedApi, unwrap } from "../../../api/typedClient";
import type { IconName } from "../../../lib/icons";
import { needsOther, type Me } from "../../../lib/reviewKeys";
import type { S } from "../../../types";
import { dateText, votesApi } from "../proxybeacon/votes";
import { storing } from "../../../lib/storing";
import { GAP, spaced } from "../../../lib/gap.ts";

// Review Queue (spec stewardiq-stewardos, slice 8): what waits for a second person, and the call that decides each kind.

export type ReviewItem = S["ReviewItem"];
export type ReviewQueue = S["ReviewQueue"];

export const reviewKey = ["stewardiq", "review-queue"] as const;

export const KIND_LABELS: Record<ReviewItem["kind"], string> = {
  outreach_draft: "Outreach draft",
  vote_override: "Vote override",
  guideline_version: "Guidelines version",
  client_exception: "Client exception",
  triage_item: "Triage item", // the row shows the item's own category label instead
};

const BODY = { note: "" };

export type Verb = "Approve" | "Reject" | "Activate" | "Adopt" | "Decline" | "Ratify";

/** The buttons of a row, in order: the first is the item's main decision, `Reject` and `Decline` its refusal. */
export const VERBS: Record<ReviewItem["kind"], Verb[]> = {
  outreach_draft: ["Approve"],
  vote_override: ["Approve", "Reject"],
  guideline_version: ["Activate"],
  client_exception: ["Adopt", "Decline"],
  triage_item: ["Ratify"],
};

/** Which buttons the signed-in person may press. Everything needs an approver who is not an author of the item,
 * except a vote override's `Reject`, which only the person who requested the override may not press. */
export function mayPress(item: ReviewItem, verb: Verb, me: Me | null): boolean {
  if (me?.role !== "approver") return false;
  if (item.kind === "vote_override" && verb === "Reject") return !needsOther(me, [item.staged_by]);
  return !needsOther(me, item.authors);
}

/** The sentence under a row whose main decision the signed-in person may not take, else null. */
export function needsLine(item: ReviewItem, me: Me | null): string | null {
  if (mayPress(item, VERBS[item.kind][0], me)) return null;
  return me && needsOther(me, item.authors) ? `Needs an approver other than ${me.user_id}` : "Needs an approver";
}

/** The kind of an item without the level: the label of a chip. */
export const kindLabel = (i: ReviewItem): string => i.category_label ?? KIND_LABELS[i.kind];

/** The icon in front of the kind. */
export const KIND_ICONS: Record<ReviewItem["kind"], IconName> = {
  outreach_draft: "Letter", vote_override: "Vote", guideline_version: "Policy", client_exception: "Exception", triage_item: "Note",
};

/** The kind of an item, for an influence claim with the level that the second person confirms. */
export function kindName(i: ReviewItem): string {
  const level = i.kind === "triage_item" ? /^VOICE L(\d)/.exec(i.title)?.[1] : undefined;
  return `${i.category_label ?? KIND_LABELS[i.kind]}${level ? `, level ${level}` : ""}`;
}

/** What the item is about: a triage title without the kind it starts with, which stands beside it. */
export const titleOf = (i: ReviewItem): string => (i.kind === "triage_item" ? i.title.replace(/^[^:]{1,40}: (?=.)/, "").replace(/^PM note: /, "") : spaced(i.title));

/** "<kind label> · <company>" over the title. */
export const kindLine = (i: ReviewItem): string => [kindName(i), i.company].filter(Boolean).join(GAP);

/** "Staged by <id> · 12 Dec" (UTC), without a date when the item has none. */
export function stagedLine(i: ReviewItem): string {
  const by = `Staged by ${i.staged_by ?? "unknown"}`;
  return i.staged_at ? `${by}${GAP}${dateText(i.staged_at).replace(/ \d{4}$/, "")}` : by;
}

/** The recommendations that wait in ProxyBeacon, not counting the overrides this page lists. */
export const beaconWaiting = (q: ReviewQueue): number => q.ballots - q.items.filter((i) => i.kind === "vote_override").length;

/** The call that decides `item` with `verb`. */
export function decide(item: ReviewItem, verb: Verb): Promise<unknown> {
  switch (item.kind) {
    case "outreach_draft":
      return storing(() => typedApi.POST("/api/stewardship/drafts/{draft_id}/approve", { params: { path: { draft_id: item.ref } }, body: BODY }).then((r) => unwrap(r)));
    case "vote_override":
      return verb === "Approve" ? votesApi.approve(item.ref) : votesApi.rejectOverride(item.ref);
    case "guideline_version":
      return votesApi.activate(Number(item.ref));
    case "client_exception":
      return storing(() => typedApi
        .POST("/api/stewardship/mandates/{mandate_id}/exceptions/{exception_id}/decision", {
          params: { path: { mandate_id: item.mandate_id ?? "", exception_id: item.ref } },
          body: { decision: verb === "Adopt" ? "adopt" : "decline" },
        })
        .then((r) => unwrap(r)));
    case "triage_item":
      return storing(() => typedApi.POST("/api/stewardship/triage/{item_id}/ratify", { params: { path: { item_id: item.ref } }, body: { comment: "" } }).then((r) => unwrap(r)));
  }
}

export const reviewApi = { queue: () => typedApi.GET("/api/stewardship/review-queue").then((r) => unwrap(r)) };
