import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { SourceTab } from "../../../components/review/ItemPanel";
import { LoadError } from "../../../components/LoadError";

/** Where a value of the matrix was read: the marked passage in its document. Give it the cell's run and item as `key`, so another
 * value starts on its own first passage. */
export function CellSource({ cell }: { cell: { run_id: string; item_key: string } }) {
  const { run_id: runId, item_key: itemKey } = cell;
  const context = useQuery({ queryKey: ["review", "context", runId, `${runId}/${itemKey}`], queryFn: () => api.getItemContext(runId, itemKey) });
  if (context.isError) return <LoadError what="The source" error={context.error} />;
  if (!context.data) return <p className="muted loading" role="status">Loading…</p>;
  return <SourceTab runId={runId} itemKey={itemKey} ctx={context.data} />;
}
