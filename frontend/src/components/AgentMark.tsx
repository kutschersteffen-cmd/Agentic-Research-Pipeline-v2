import { OrbMark, type MarkSize } from "./OrbMark";

/**
 * The agent mark (DESIGN.md, The agent mark): the logo's drawing, shown next to an agent that acts.
 * `named` when the agent's name is beside it, so the mark is decoration for screen readers.
 */
export function AgentMark({ size, working = false, named = false }: { size: MarkSize; working?: boolean; named?: boolean }) {
  return <OrbMark size={size} working={working} label={named ? undefined : "Agent"} className="agent-mark" />;
}
