import type { ProposalDGraphNode, ScopeIssuerRow } from "./themeLabModel";

export interface ThemeLabValueChainSvgProps {
  nodes: ProposalDGraphNode[];
  issuers: ScopeIssuerRow[];
  selectedNodeId: string | null;
  onSelectNode: (node: ProposalDGraphNode) => void;
  companyMode: "all" | "selected" | "off";
  direction: "Upstream" | "Both" | "Downstream";
  statusFilter: "All" | "Approved" | "Proposed";
  expandedNodeIds: Set<string>;
  onToggleExpandNode: (nodeId: string) => void;
  onSelectIssuer?: (issuer: ScopeIssuerRow) => void;
}

const LANE_X: Record<string, number> = {
  upstream: 120,
  core: 360,
  downstream: 600,
};

function normalizeLane(node: ProposalDGraphNode): "upstream" | "core" | "downstream" {
  const raw = (node.role || node.node_type || "core").toLowerCase();
  if (raw.includes("up") || raw.includes("input") || raw.includes("material") || raw.includes("supply")) {
    return "upstream";
  }
  if (raw.includes("down") || raw.includes("end") || raw.includes("offtake") || raw.includes("demand")) {
    return "downstream";
  }
  return "core";
}

/** Interactive Proposal D SVG Value-Chain Graph with flowchart arrows and expandable connected company nodes. */
export function ThemeLabValueChainSvg({
  nodes,
  issuers,
  selectedNodeId,
  onSelectNode,
  companyMode,
  direction,
  statusFilter,
  expandedNodeIds,
  onToggleExpandNode,
  onSelectIssuer,
}: ThemeLabValueChainSvgProps) {
  const filtered = nodes.filter((n) => {
    const lane = normalizeLane(n);
    if (direction === "Upstream" && lane === "downstream") return false;
    if (direction === "Downstream" && lane === "upstream") return false;
    if (statusFilter === "Approved" && n.status && n.status.toLowerCase() !== "approved") return false;
    if (statusFilter === "Proposed" && n.status && n.status.toLowerCase() === "approved") return false;
    return true;
  });

  const lanes: Record<"upstream" | "core" | "downstream", ProposalDGraphNode[]> = {
    upstream: [],
    core: [],
    downstream: [],
  };
  for (const n of filtered) {
    lanes[normalizeLane(n)].push(n);
  }

  const positions = new Map<string, { x: number; y: number; lane: "upstream" | "core" | "downstream" }>();
  (["upstream", "core", "downstream"] as const).forEach((lane) => {
    lanes[lane].forEach((n, idx) => {
      positions.set(n.id, { x: LANE_X[lane], y: 66 + idx * 102, lane });
    });
  });

  const maxRows = Math.max(lanes.upstream.length, lanes.core.length, lanes.downstream.length, 2);
  const svgHeight = Math.max(290, 96 + maxRows * 102);

  // Connect upstream -> core -> downstream with clean flowchart arrows
  const edges: Array<{ from: string; to: string }> = [];
  for (const u of lanes.upstream) {
    for (const c of lanes.core) {
      edges.push({ from: u.id, to: c.id });
    }
  }
  for (const c of lanes.core) {
    for (const d of lanes.downstream) {
      edges.push({ from: c.id, to: d.id });
    }
  }

  if (filtered.length === 0) {
    return (
      <div className="tl-pd-card" style={{ textAlign: "center", padding: "24px 16px" }}>
        <p className="muted" style={{ margin: 0 }}>
          No value-chain nodes match the current filter. Synthesize the ThemeGraph or broaden direction/status filters.
        </p>
      </div>
    );
  }

  return (
    <div className="tl-pd-svg-wrap" role="region" aria-label="Interactive ThemeGraph Value Chain">
      <svg
        viewBox={`0 0 740 ${svgHeight}`}
        width="100%"
        style={{ display: "block", maxHeight: 440 }}
        aria-label="ThemeGraph Value-Chain Flowchart"
      >
        <defs>
          <marker id="tl-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#7D8FA3" />
          </marker>
          <marker id="tl-arrow-co" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#2563EB" />
          </marker>
        </defs>

        {/* Lane column headers */}
        <text x={120} y={24} textAnchor="middle" fontSize="10" fontWeight="700" fill="#475569" letterSpacing="0.06em">
          UPSTREAM INPUTS
        </text>
        <text x={360} y={24} textAnchor="middle" fontSize="10" fontWeight="700" fill="#071426" letterSpacing="0.06em">
          CORE ACTIVITIES
        </text>
        <text x={600} y={24} textAnchor="middle" fontSize="10" fontWeight="700" fill="#475569" letterSpacing="0.06em">
          DOWNSTREAM OFFTAKE
        </text>

        {/* Flowchart edges */}
        {edges.map((e, i) => {
          const p1 = positions.get(e.from);
          const p2 = positions.get(e.to);
          if (!p1 || !p2) return null;
          const x1 = p1.x + 86;
          const y1 = p1.y;
          const x2 = p2.x - 86;
          const y2 = p2.y;
          const mx = (x1 + x2) / 2;
          return (
            <path
              key={`${e.from}-${e.to}-${i}`}
              d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
              fill="none"
              stroke="#B5C5D4"
              strokeWidth="1.4"
              markerEnd="url(#tl-arrow)"
            />
          );
        })}

        {/* Activity nodes + connected matched company nodes */}
        {filtered.map((node, idx) => {
          const pos = positions.get(node.id);
          if (!pos) return null;
          const isSel = selectedNodeId === node.id;
          const matchedCos = issuers.filter(
            (c) =>
              c.matchedActivityIds.includes(node.id) ||
              (idx === 0 && c.matchedActivityIds.includes("act_electrolyser")) ||
              (idx === 1 && c.matchedActivityIds.includes("act_storage")) ||
              (idx === 2 && c.matchedActivityIds.includes("act_pgm")),
          );
          const showCos =
            companyMode === "all" ||
            (companyMode === "selected" && (isSel || expandedNodeIds.has(node.id)));

          return (
            <g key={node.id}>
              <g
                className="tl-pd-svg-node"
                role="button"
                tabIndex={0}
                aria-label={`Activity node ${node.label}`}
                style={{ cursor: "pointer" }}
                onClick={() => {
                  onSelectNode(node);
                  onToggleExpandNode(node.id);
                }}
                onKeyDown={(ev) => {
                  if (ev.key === "Enter" || ev.key === " ") {
                    ev.preventDefault();
                    onSelectNode(node);
                    onToggleExpandNode(node.id);
                  }
                }}
              >
                <rect
                  x={pos.x - 84}
                  y={pos.y - 24}
                  width={168}
                  height={48}
                  rx={2}
                  fill={isSel ? "#EBF2FC" : "#FFFFFF"}
                  stroke={isSel ? "#1D4ED8" : "#CBD5E1"}
                  strokeWidth={isSel ? 1.8 : 1}
                />
                <text x={pos.x - 74} y={pos.y - 5} fontSize="11.5" fontWeight="600" fill="#071426">
                  {node.label.length > 22 ? `${node.label.slice(0, 21)}…` : node.label}
                </text>
                <text x={pos.x - 74} y={pos.y + 13} fontSize="10" fill="#64748B">
                  {(node.status ?? "Approved")} · {matchedCos.length} issuers
                </text>
              </g>

              {showCos &&
                matchedCos.slice(0, 3).map((co, cIdx) => {
                  const cx = pos.x - 54 + cIdx * 54;
                  const cy = pos.y + 42;
                  return (
                    <g
                      key={`${node.id}-${co.id}`}
                      role="button"
                      tabIndex={0}
                      aria-label={`Connected issuer ${co.name}`}
                      style={{ cursor: "pointer" }}
                      onClick={(ev) => {
                        ev.stopPropagation();
                        onSelectIssuer?.(co);
                      }}
                    >
                      <line
                        x1={pos.x}
                        y1={pos.y + 24}
                        x2={cx}
                        y2={cy - 10}
                        stroke="#93C5FD"
                        strokeWidth="1"
                        markerEnd="url(#tl-arrow-co)"
                      />
                      <rect
                        x={cx - 25}
                        y={cy - 10}
                        width={50}
                        height={20}
                        rx={2}
                        fill="#F8FAFC"
                        stroke="#93C5FD"
                        strokeWidth="1"
                      />
                      <text x={cx} y={cy + 3} textAnchor="middle" fontSize="9" fontWeight="600" fill="#1E3A8A">
                        {co.ticker.split(".")[0]}
                      </text>
                    </g>
                  );
                })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
