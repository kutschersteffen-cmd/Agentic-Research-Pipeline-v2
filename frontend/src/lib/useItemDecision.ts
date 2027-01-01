import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { apiMessage } from "./apiError";
import { announce } from "./announce";
import { itemTitle } from "./itemTitle";
import { numberInQuote, passageLines, type DecidedAs } from "./reviewRows";
import type { ItemContext, ItemDecisionBody, ReviewItem } from "../types";
import { readFirst } from "./storing";

const SPOKEN = { approve: "Approved", reject: "Rejected", correct: "Changed", escalate: "Escalated" };

/** What the server refuses, as the person who typed the value reads it. */
const REFUSED = {
  "a correction needs a citation": "This value has no passage, so a new value would have no source. Reject it and write the right value in the note.",
};

/** What a value says, to see whether it is still the one the person was shown. */
const valueOf = (i: ReviewItem) => {
  const { value, value_state, unit } = (i.payload.field ?? {}) as { value?: unknown; value_state?: unknown; unit?: unknown };
  return JSON.stringify([value, value_state, unit]);
};

/** Approving a value without opening it: its context is read for the etag, then the approval goes the way `Approve` sends it. */
export async function approveValue(item: ReviewItem): Promise<DecidedAs> {
  const { etag, item: now } = await readFirst(() => api.getItemContext(item.run_id, item.item_key));
  if (now && valueOf(now) !== valueOf(item)) throw new Error("The value changed after the list was loaded. Open it and decide it there.");
  const { state, decided_at } = await api.decideItem(item.run_id, item.item_key, { decision: "approve", reason_code: "confirmed", corrected_value: null, correction_citation: null, comment: null, context_etag: etag });
  announce(`Approved: ${itemTitle(item)}`);
  return { decision: "approve", state, at: decided_at };
}

/** Deciding one value of an Argus run through the review decision route. `decide` keeps its identity, so a selection that calls it
 * is not published again on every render; `note` is the text typed in the panel head, read when the decision is made. */
export function useItemDecision(item: ReviewItem | null, ctx: ItemContext | undefined, onDone: (done: DecidedAs) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const note = useRef("");
  const itemKey = item && `${item.run_id}/${item.item_key}`;
  useEffect(() => { note.current = ""; setError(null); }, [itemKey]); // the note and a refusal belong to the item they were for

  async function run(decision: ItemDecisionBody["decision"], extra: Partial<ItemDecisionBody> = {}) {
    if (!item || !ctx || busy) return;
    setBusy(true);
    setError(null);
    // A new number is cited from the passage that holds it; the first one is the passage the Source tab opens on.
    const passages = passageLines(ctx).map((l) => l.evidence);
    const evidence = passages.find((e) => numberInQuote(e.quote, extra.corrected_value?.value)) ?? passages[0];
    const body: ItemDecisionBody = {
      decision, reason_code: decision === "approve" ? "confirmed" : "other", corrected_value: null, correction_citation: null, comment: note.current.trim() || null, context_etag: ctx.etag, ...extra,
    };
    if (decision === "correct" && evidence) body.correction_citation = { doc_id: evidence.doc_id, doc_type: evidence.doc_type, quote: evidence.quote };
    try {
      const { state, decided_at } = await api.decideItem(item.run_id, item.item_key, body);
      announce(`${SPOKEN[decision]}: ${itemTitle(item)}`);
      onDone({ decision, state, at: decided_at });
    } catch (err) {
      const text = (err as Error).message;
      setError(text.includes("corrected number not in the cited text")
        ? /\d/.test(evidence?.quote ?? "") ? "This number is not in the marked text. Type a number from the marked text, or reject the value and write the right one in the note."
          : "The marked text has no number, so a new value would have no source. Reject the value and write the right one in the note."
        : Object.entries(REFUSED).find(([code]) => text.includes(code))?.[1] ?? apiMessage(err));
    } finally {
      setBusy(false);
    }
  }
  const latest = useRef(run);
  latest.current = run;
  const decide = useCallback((decision: ItemDecisionBody["decision"], extra?: Partial<ItemDecisionBody>) => latest.current(decision, extra), []);
  return { busy, error, setError, note, decide };
}
