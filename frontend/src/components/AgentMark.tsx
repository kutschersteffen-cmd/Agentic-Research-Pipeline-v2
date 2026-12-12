import { agentMarkParts, type MarkPart, type MarkSize } from "../lib/agentMark";

const INK = "var(--orb-ink)";
const HOT = "var(--orb-hot)";
const TURNS = new Set(["band", "orbit", "dashed-orbit"]);

function shape(p: MarkPart, key: number, strokeWidth: number) {
  const hot = p.kind === "iris";
  const line = { fill: "none", stroke: hot ? HOT : INK, strokeWidth, strokeLinecap: "round" as const, opacity: p.opacity, strokeDasharray: p.dash };
  if (p.d) return <path key={key} {...line} d={p.d} />;
  if (p.rx) return <ellipse key={key} {...line} cx={100} cy={100} rx={p.rx} ry={p.ry} transform={`rotate(${p.rot} 100 100)`} />;
  return <circle key={key} {...line} cx={100} cy={100} r={p.r} />;
}

/**
 * The agent mark (spec orb-drawn, slice 2): a hairline drawing of the Orb that stands next to an agent that acts.
 * `named` when the agent's name is beside it, so the mark is decoration for screen readers.
 */
export function AgentMark({ size, working = false, named = false }: { size: MarkSize; working?: boolean; named?: boolean }) {
  const { strokePx, parts } = agentMarkParts(size);
  const strokeWidth = (strokePx * 200) / size;
  const core = parts.find((p) => p.kind === "core")!;
  const drawn = parts.filter((p) => p.kind !== "core");
  const a11y = named ? { "aria-hidden": true } : { role: "img", "aria-label": "Agent" };
  return (
    <svg className={working ? "agent-mark work" : "agent-mark"} viewBox="0 0 200 200" width={size} height={size} {...a11y}>
      {drawn.filter((p) => !TURNS.has(p.kind)).map((p, i) => shape(p, i, strokeWidth))}
      <g className="agent-mark-orbit">{drawn.filter((p) => TURNS.has(p.kind)).map((p, i) => shape(p, i, strokeWidth))}</g>
      <circle data-part="core" cx={100} cy={100} r={core.r} fill={working ? "var(--orb-working)" : HOT} />
    </svg>
  );
}
