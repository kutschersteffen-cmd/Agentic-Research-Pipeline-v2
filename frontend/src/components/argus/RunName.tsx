import { useQuery } from "@tanstack/react-query";
import { runHeadline } from "../../lib/argusStart";
import { runListQuery } from "../../lib/sharedQueries";

/** The run a page is about, by its name and start; the id is its tooltip, and stands in until the run is known. */
export function RunName({ runId }: { runId: string }) {
  const run = useQuery(runListQuery).data?.find((r) => r.run_id === runId);
  return <span className="scr-run" title={runId}>{run ? runHeadline(run) : runId}</span>;
}
