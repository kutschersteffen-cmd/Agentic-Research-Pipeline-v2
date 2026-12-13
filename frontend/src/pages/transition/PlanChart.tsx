import { useState } from "react";
import { isPlaced, oneDecimal, type CompanyRow } from "../../lib/frameworkAssess";

const SIZE = 320;
const PAD = 36;
const at = (value: number) => PAD + (value / 100) * (SIZE - 2 * PAD);
const X_GUIDES = [45, 75];
const Y_GUIDES = [45, 70];
const X_TICKS = [0, ...X_GUIDES, 100];
const Y_TICKS = [0, ...Y_GUIDES, 100];

/** Credibility (x) against feasibility (y), one point per company that has both. The guide lines are the tier limits. */
export function PlanChart({ rows }: { rows: CompanyRow[] }) {
  const placed = rows.filter(isPlaced);
  const [active, setActive] = useState<string | null>(null);
  const shown = placed.find((r) => r.issuer_ref === active);
  return (
    <figure className="pa-chart">
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="group" aria-label="Credibility against feasibility">
        <rect className="pa-frame" x={PAD} y={PAD} width={SIZE - 2 * PAD} height={SIZE - 2 * PAD} />
        {X_GUIDES.map((v) => <line key={`x${v}`} className="pa-guide" x1={at(v)} x2={at(v)} y1={PAD} y2={SIZE - PAD} />)}
        {Y_GUIDES.map((v) => <line key={`y${v}`} className="pa-guide" x1={PAD} x2={SIZE - PAD} y1={SIZE - at(v)} y2={SIZE - at(v)} />)}
        {X_TICKS.map((v) => <text key={`tx${v}`} className="pa-tick" x={at(v)} y={SIZE - PAD + 12} textAnchor="middle">{v}</text>)}
        {Y_TICKS.map((v) => <text key={`ty${v}`} className="pa-tick" x={PAD - 5} y={SIZE - at(v) + 3} textAnchor="end">{v}</text>)}
        <text className="pa-axis" x={SIZE / 2} y={SIZE - 6} textAnchor="middle">Credibility</text>
        <text className="pa-axis" x={10} y={SIZE / 2} textAnchor="middle" transform={`rotate(-90 10 ${SIZE / 2})`}>Feasibility</text>
        {placed.map((r) => (
          <g key={r.issuer_ref} className="pa-point" tabIndex={0} role="img" onFocus={() => setActive(r.issuer_ref)} onBlur={() => setActive(null)} onMouseEnter={() => setActive(r.issuer_ref)} onMouseLeave={() => setActive(null)} aria-label={`${r.company}: credibility ${oneDecimal(r.credibility)}, feasibility ${oneDecimal(r.feasibility)}`}>
            <circle cx={at(r.credibility)} cy={SIZE - at(r.feasibility)} r={6} />
          </g>
        ))}
        {/* drawn after every point, so the label of the focused one is never covered */}
        {shown && <text className="pa-label" x={at(shown.credibility)} y={SIZE - at(shown.feasibility) - 11} textAnchor="middle" aria-hidden="true">{shown.company}</text>}
      </svg>
      <figcaption className="muted">{rows.length - placed.length} not placed</figcaption>
    </figure>
  );
}
