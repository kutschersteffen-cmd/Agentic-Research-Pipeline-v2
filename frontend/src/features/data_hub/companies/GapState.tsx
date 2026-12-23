import { reviewHref } from "../../../lib/argusFlow";
import type { S } from "../../../types";

/** How far the extraction of a missing value is: running, waiting for review, or how the last one ended. */
export function GapState({ gap }: { gap: S["Gap"] }) {
  if (gap.state === "running") return <p className="muted" role="status">Extracting from the annual report.</p>;
  if (gap.state === "review") return <p className="muted">Extracted, waiting for your review. {gap.run_id && <a href={reviewHref(gap.run_id)}>Review</a>}</p>;
  return gap.note ? <p className="muted">{gap.note}</p> : null;
}
