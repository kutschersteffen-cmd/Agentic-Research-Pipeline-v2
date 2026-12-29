import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { SourceTab } from "../../../components/review/ItemPanel";
import { LoadError } from "../../../components/LoadError";

/** Where a value of the matrix was read: the marked passage in its document. Give it the cell's run and item as `key`, so another
 * value starts on its own first passage. */
export function CellSource({ cell }: { cell: { run_id?: string | null; item_key?: string | null } }) {
  // A calculated value has no run or item of its own: it comes from other cells.
  if (!cell.run_id || !cell.item_key) return <p className="muted">Calculated from other values.</p>;
  return <ReadSource runId={cell.run_id} itemKey={cell.item_key} />;
}

function ReadSource({ runId, itemKey }: { runId: string; itemKey: string }) {
  const context = useQuery({ queryKey: ["review", "context", runId, `${runId}/${itemKey}`], queryFn: () => api.getItemContext(runId, itemKey) });
  if (context.isError) return <LoadError what="The source" error={context.error} />;
  if (!context.data) return <p className="muted loading" role="status">Loading…</p>;
  return <SourceTab runId={runId} itemKey={itemKey} ctx={context.data} />;
}
