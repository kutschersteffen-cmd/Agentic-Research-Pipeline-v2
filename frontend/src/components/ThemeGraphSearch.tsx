import { useState } from "react";
import type { GraphNode } from "../lib/themeGraphView";

/** Finds a node of the graph by its name. */
export function NodeSearch({ nodes, onPick }: { nodes: GraphNode[]; onPick: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const hits = q ? nodes.filter((n) => n.name.toLowerCase().includes(q)).slice(0, 8) : [];
  return (
    <div className="tg-search">
      <input type="search" aria-label="Find a node" placeholder="Find a node" value={query} onChange={(e) => setQuery(e.target.value)} />
      {hits.length > 0 && (
        <ul role="listbox" aria-label="Matching nodes">
          {hits.map((n) => (
            <li key={n.node_id} role="option" aria-selected={false}>
              <button type="button" onClick={() => { setQuery(""); onPick(n.node_id); }}>{n.name}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
