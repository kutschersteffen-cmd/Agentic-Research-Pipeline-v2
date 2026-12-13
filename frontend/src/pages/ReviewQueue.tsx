import { ArgusReview } from "./ArgusReview";
import type { ReviewableRunKind, WaitingCounts } from "../types";

interface Props {
  pendingReview?: { kind: ReviewableRunKind; runId: string } | null;
  /** App's /api/waiting answer; null until it answers or when it fails, so the note never shows a guess. */
  waiting?: WaitingCounts | null;
}

/** Needs you (`#/review`, `#/review/<kind>/<run id>`): the Review screen over the open items of every workspace. */
export function ReviewQueue({ pendingReview, waiting = null }: Props = {}) {
  return <ArgusReview runId={null} itemKey={null} needsYou={{ pendingReview, waiting }} />;
}
