import { useElapsed } from "../lib/useElapsed";
import { quietText } from "../lib/runs";
import type { RunManifest } from "../types";

/** Says when a running run has not reported for a while, so that "running" is never the last word on a run that hangs. It looks at the
 * clock by itself: a quiet run is one whose data does not change. */
export function QuietRun({ run }: { run: Pick<RunManifest, "status" | "updated_at" | "batch_wait"> }) {
  useElapsed(run.status === "running");
  const text = quietText(run);
  return text && <span className="run-quiet" role="status">{text}</span>;
}
