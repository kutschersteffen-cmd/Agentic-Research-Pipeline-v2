import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Scoring } from "../../../../lib/frameworks";
import { referenceLibraryApi } from "../../../../lib/referenceLibrary";

type NodeKind = "indicator" | "group" | "logic" | "rule" | "bucket";
type ServedGraph = NonNullable<Scoring["canvas_graph"]>;

function hasCycle(graph: ServedGraph): string[] {
  const nodes = graph.nodes;
  const edges = graph.edges;
  const indeg = new Map<string, number>(nodes.map((n) => [n.id, 0]));
  const adj = new Map<string, string[]>(nodes.map((n) => [n.id, []]));
  for (const e of edges) {
    if (!adj.has(e.source) || !indeg.has(e.target)) continue;
    adj.get(e.source)!.push(e.target);
    indeg.set(e.target, (indeg.get(e.target) ?? 0) + 1);
  }
  const q = [...indeg.entries()].filter(([, d]) => d === 0).map(([id]) => id);
  const visited = new Set<string>();
  while (q.length > 0) {
    const cur = q.shift()!;
    visited.add(cur);
    for (const nxt of adj.get(cur) ?? []) {
      const nextDeg = (indeg.get(nxt) ?? 1) - 1;
      indeg.set(nxt, nextDeg);
      if (nextDeg === 0) q.push(nxt);
    }
  }
  return nodes.map((n) => n.id).filter((id) => !visited.has(id));
}

export function CanvasBuilder({
  graph,
  onChange,
  locked,
}: {
  graph: ServedGraph;
  onChange: (next: ServedGraph) => void;
  locked: boolean;
}) {
  const nodes = graph.nodes ?? [];
  const edges = graph.edges ?? [];
  const [selectedId, setSelectedId] = useState<string | null>(nodes[0]?.id ?? null);
  const [connectTo, setConnectTo] = useState<string>("");
  const [connectPort, setConnectPort] = useState<"main" | "cond">("main");

  const templates = useQuery({
    queryKey: ["design-studio", "canvas-templates"],
    queryFn: referenceLibraryApi.listCanvasTemplates,
  });

  const cycleNodes = hasCycle(graph);
  const selected = nodes.find((n) => n.id === selectedId) ?? nodes[0] ?? null;

  const addNode = (kind: NodeKind) => {
    const id = `n_${kind}_${Date.now().toString(36)}`;
    const xByKind: Record<NodeKind, number> = { indicator: 30, group: 250, logic: 250, rule: 470, bucket: 680 };
    const nextNode = {
      id,
      kind,
      label: `${kind.charAt(0).toUpperCase() + kind.slice(1)} ${nodes.length + 1}`,
      x: xByKind[kind],
      y: 32 + (nodes.filter((n) => n.kind === kind).length * 88),
      config: {},
    };
    onChange({ nodes: [...nodes, nextNode], edges });
    setSelectedId(id);
  };

  const autoLayout = () => {
    const cols: Record<string, number> = { indicator: 30, group: 250, logic: 250, rule: 470, bucket: 680 };
    const counts: Record<number, number> = {};
    const laid = nodes.map((n) => {
      const x = cols[n.kind] ?? 250;
      const row = counts[x] ?? 0;
      counts[x] = row + 1;
      return { ...n, x, y: 28 + row * 86 };
    });
    onChange({ nodes: laid, edges });
  };

  const addEdge = () => {
    if (!selected || !connectTo || selected.id === connectTo) return;
    const id = `e_${Date.now().toString(36)}`;
    onChange({ nodes, edges: [...edges, { id, source: selected.id, target: connectTo, port: connectPort, weight: 1 }] });
    setConnectTo("");
  };

  const removeSelected = () => {
    if (!selected) return;
    onChange({
      nodes: nodes.filter((n) => n.id !== selected.id),
      edges: edges.filter((e) => e.source !== selected.id && e.target !== selected.id),
    });
    setSelectedId(null);
  };

  const byId = new Map(nodes.map((n) => [n.id, n]));

  return (
    <section aria-label="Visual Rating Canvas" className="ra-canvas-wrap">
      <div className="ra-canvas-toolbar">
        {!locked && (
          <>
            {(["indicator", "group", "logic", "rule", "bucket"] as NodeKind[]).map((k) => (
              <button key={k} type="button" className="secondary" onClick={() => addNode(k)}>
                + {k.charAt(0).toUpperCase() + k.slice(1)}
              </button>
            ))}
            <button type="button" className="secondary" onClick={autoLayout}>Auto-Layout</button>
            <select
              aria-label="Load canvas template"
              defaultValue=""
              onChange={(e) => {
                const tpl = templates.data?.templates.find((t) => t.id === e.target.value);
                if (tpl) {
                  const normalized: ServedGraph = {
                    nodes: (tpl.graph.nodes ?? []).map((n) => ({
                      id: n.id, kind: n.kind, label: n.label, x: n.x ?? 0, y: n.y ?? 0, config: n.config ?? {},
                    })),
                    edges: (tpl.graph.edges ?? []).map((ed) => ({
                      id: ed.id ?? "", source: ed.source, target: ed.target, port: ed.port ?? "main", weight: ed.weight ?? 1,
                    })),
                  };
                  onChange(normalized);
                  setSelectedId(normalized.nodes[0]?.id ?? null);
                }
              }}
            >
              <option value="">Load template…</option>
              {(templates.data?.templates ?? []).map((t) => (
                <option key={t.id} value={t.id}>{t.name}</option>
              ))}
            </select>
          </>
        )}
        <span className="muted" style={{ marginLeft: "auto", fontSize: 12 }}>
          {cycleNodes.length === 0 ? `DAG valid (${nodes.length} nodes · ${edges.length} edges)` : `Cycle detected: ${cycleNodes.join(", ")}`}
        </span>
      </div>

      {cycleNodes.length > 0 && (
        <p className="error-text" role="alert">
          Cycle detected involving nodes: {cycleNodes.join(", ")}. Remove a back-edge before saving.
        </p>
      )}

      <div className="ra-canvas-grid">
        <div className="ra-canvas-stage">
          <svg className="ra-canvas-edges" viewBox="0 0 900 440" preserveAspectRatio="none">
            {edges.map((e, idx) => {
              const s = byId.get(e.source);
              const t = byId.get(e.target);
              if (!s || !t) return null;
              const x1 = (s.x ?? 0) + 168;
              const y1 = (s.y ?? 0) + 26;
              const x2 = t.x ?? 0;
              const y2 = (t.y ?? 0) + 26;
              const mx = (x1 + x2) / 2;
              return (
                <path
                  key={e.id || idx}
                  d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
                  fill="none"
                  className={e.port === "cond" ? "ra-svg-edge-cond" : "ra-svg-edge"}
                />
              );
            })}
          </svg>
          {nodes.map((n) => (
            <button
              key={n.id}
              type="button"
              className={`ra-cnode ${selected?.id === n.id ? "sel" : ""}`}
              style={{ left: n.x ?? 20, top: n.y ?? 20 }}
              onClick={() => setSelectedId(n.id)}
            >
              <span className="ra-cnode-kind">{n.kind}</span>
              <span className="ra-cnode-lbl">{n.label}</span>
            </button>
          ))}
        </div>

        <aside className="ra-canvas-inspector" aria-label="Canvas Node Inspector">
          <div className="ra-bp-head"><span className="ra-sq" /><strong>Node Inspector</strong></div>
          {!selected ? (
            <p className="muted" style={{ fontSize: 12 }}>Select a node on the canvas to edit its label or wire edges.</p>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <label className="field-label">
                Label
                <input
                  value={selected.label}
                  disabled={locked}
                  onChange={(e) =>
                    onChange({
                      nodes: nodes.map((n) => (n.id === selected.id ? { ...n, label: e.target.value } : n)),
                      edges,
                    })
                  }
                />
              </label>
              {!locked && (
                <>
                  <label className="field-label">
                    Connect output to…
                    <select value={connectTo} onChange={(e) => setConnectTo(e.target.value)}>
                      <option value="">Choose target node…</option>
                      {nodes.filter((n) => n.id !== selected.id).map((n) => (
                        <option key={n.id} value={n.id}>{n.label} ({n.kind})</option>
                      ))}
                    </select>
                  </label>
                  <div style={{ display: "flex", gap: 6 }}>
                    <select aria-label="Edge port" value={connectPort} onChange={(e) => setConnectPort(e.target.value as "main" | "cond")}>
                      <option value="main">main port</option>
                      <option value="cond">cond port</option>
                    </select>
                    <button type="button" className="secondary" disabled={!connectTo} onClick={addEdge}>Connect</button>
                  </div>
                  <button type="button" className="secondary" onClick={removeSelected}>Remove node</button>
                </>
              )}
            </div>
          )}
        </aside>
      </div>
    </section>
  );
}
