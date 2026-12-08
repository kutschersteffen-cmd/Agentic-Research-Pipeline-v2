import { useMe } from "../lib/reviewer";
import { queueItems, type GraphEdge, type GraphEntry, type GraphNode } from "../lib/themeGraphView";
import { ReviewBox, useReview } from "./ThemeGraphReview";

interface Props {
  graph: { nodes: GraphNode[]; edges: GraphEdge[]; entries?: GraphEntry[] };
  taxonomyId: string;
  version: number;
  /** A ratified version: the rows stay readable but nothing can be decided. */
  readOnly?: boolean;
}

/** Everything the graph proposes and nobody decided yet, one row per item. Approvers decide in the row. */
export function ThemeGraphQueue({ graph, taxonomyId, version, readOnly }: Props) {
  const me = useMe();
  const decide = useReview(taxonomyId, version);
  const items = queueItems(graph);
  if (items.length === 0) return <p className="muted tg-queue-empty">Nothing waits for a review.</p>;
  const canDecide = me?.role === "approver" && !readOnly;
  return (
    <ul className="tg-queue" aria-label="Review queue">
      {items.map((item) => (
        <li key={item.id} className="tg-queue-row">
          <span className="tg-queue-kind">{item.kind}</span>
          <div className="tg-queue-what">
            <strong>{item.label}</strong>
            {item.source && <p className="muted">{item.source.title}: “{item.source.quote}”</p>}
          </div>
          {canDecide && <ReviewBox about={item.label} onReview={(d, r) => decide(item.id, d, r)} />}
        </li>
      ))}
    </ul>
  );
}
