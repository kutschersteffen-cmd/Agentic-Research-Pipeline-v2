import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { SourceTab } from "../../../components/review/ItemPanel";
import { errorDetail } from "../../../lib/barrier";

/** The panel's Source tab for one value of a project: the passage it was read from. */
export function CellSource({ cell }: { cell: { run_id: string; item_key: string } }) {
  const context = useQuery({ queryKey: ["review", "context", cell.run_id, cell.item_key], queryFn: () => api.getItemContext(cell.run_id, cell.item_key) });
  if (context.isError) return <p className="error-text" role="alert">{errorDetail(context.error)}</p>;
  return <SourceTab runId={cell.run_id} itemKey={cell.item_key} ctx={context.data} />;
}
