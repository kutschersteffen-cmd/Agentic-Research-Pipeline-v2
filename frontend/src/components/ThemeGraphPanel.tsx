import { KIND_LABEL, type GraphEdge, type GraphNode } from "../lib/themeGraphView";

const STATUS_LABEL = { approved: "Approved", proposed: "Proposed", rejected: "Rejected" } as const;

interface Props {
  node: GraphNode;
  distance: number | null;
  edges: GraphEdge[];
  names: Map<string, string>;
}

/** What is known about the focus node, with every link that touches it (structure and negative links included). */
export function ThemeGraphPanel({ node, distance, edges, names }: Props) {
  const quote = node.sources[0]?.quote;
  return (
    <aside className="tg-panel" aria-label="Node details">
      <p className="tg-panel-kind">
        {KIND_LABEL[node.kind]} <span className="tg-status" data-status={node.status}>{STATUS_LABEL[node.status]}</span>
      </p>
      <h2>{node.name}</h2>
      {node.definition && <p>{node.definition}</p>}
      <dl className="tg-facts">
        <dt>Codes</dt>
        <dd>{node.industry_codes.length ? node.industry_codes.map((c) => `${c.scheme} ${c.code}`).join(", ") : "—"}</dd>
        <dt>Steps to the theme</dt>
        <dd>{distance ?? "—"}</dd>
        <dt>Source quote</dt>
        <dd>{quote ? `“${quote}”` : "—"}</dd>
      </dl>
      <h3>Links</h3>
      <ul className="tg-links" aria-label="Links">
        {edges.map((e) => {
          const outgoing = e.from_node_id === node.node_id;
          return (
            <li key={e.edge_id}>
              <code>{outgoing ? "→" : "←"} {e.relation}</code>
              <span>{names.get(outgoing ? e.to_node_id : e.from_node_id)}</span>
              <span className="tg-link-status" data-status={e.status}>{STATUS_LABEL[e.status]}</span>
            </li>
          );
        })}
        {edges.length === 0 && <li className="muted">No links yet.</li>}
      </ul>
    </aside>
  );
}
