import { useState } from "react";
import { ReviewBox, type Decision } from "./ThemeGraphReview";
import { KIND_LABEL, codeLines, type GraphEdge, type GraphNode, type NodeCode } from "../lib/themeGraphView";

const STATUS_LABEL = { approved: "Approved", proposed: "Proposed", rejected: "Rejected" } as const;

interface Props {
  node: GraphNode;
  distance: number | null;
  edges: GraphEdge[];
  names: Map<string, string>;
  /** The code links of this node, any status. */
  codes?: NodeCode[];
  /** Given to approvers only: approve or reject a proposed node or link by its id. */
  onReview?: (itemId: string, decision: Decision, reason: string) => Promise<unknown>;
}

/** What is known about the focus node, with every link that touches it (structure and negative links included). */
export function ThemeGraphPanel({ node, distance, edges, names, codes = [], onReview }: Props) {
  const [open, setOpen] = useState<string | null>(null);
  const quote = node.sources[0]?.quote;
  const codeRows = codeLines(codes, node.industry_codes);
  return (
    <aside className="tg-panel" aria-label="Node details">
      <p className="tg-panel-kind">
        {KIND_LABEL[node.kind]} <span className="tg-status" data-status={node.status}>{STATUS_LABEL[node.status]}</span>
      </p>
      <h2>{node.name}</h2>
      {node.definition && <p>{node.definition}</p>}
      <dl className="tg-facts">
        <dt>Codes</dt>
        <dd>{codeRows.length ? codeRows.map((line) => <div key={line}>{line}</div>) : "—"}</dd>
        <dt>Steps to the theme</dt>
        <dd>{distance ?? "—"}</dd>
        <dt>Source quote</dt>
        <dd>{quote ? `“${quote}”` : "—"}</dd>
      </dl>
      {onReview && node.status === "proposed" && <ReviewBox key={node.node_id} about={node.name} onReview={(d, r) => onReview(node.node_id, d, r)} />}
      <h3>Links</h3>
      <ul className="tg-links" aria-label="Links">
        {edges.map((e) => {
          const outgoing = e.from_node_id === node.node_id;
          const other = names.get(outgoing ? e.to_node_id : e.from_node_id);
          const row = (
            <>
              <code>{outgoing ? "→" : "←"} {e.relation}</code>
              <span>{other}</span>
              <span className="tg-link-status" data-status={e.status}>{STATUS_LABEL[e.status]}</span>
            </>
          );
          if (!onReview || e.status !== "proposed") return <li key={e.edge_id}>{row}</li>;
          const isOpen = open === e.edge_id;
          return (
            <li key={e.edge_id} className="tg-link-review">
              <button type="button" className="tg-link-open" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : e.edge_id)}>{row}</button>
              {isOpen && <ReviewBox about={`${e.relation} ${other}`} onReview={(d, r) => onReview(e.edge_id, d, r)} />}
            </li>
          );
        })}
        {edges.length === 0 && <li className="muted">No links yet.</li>}
      </ul>
    </aside>
  );
}
