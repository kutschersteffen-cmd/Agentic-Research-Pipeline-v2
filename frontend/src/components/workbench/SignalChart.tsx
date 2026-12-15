import "../../styles/themeLab.css";
import type { RadarTheme } from "../../types";

const W = 280;
const H = 84;
const PAD = 8;

/** The mentions of a theme over the radar's scans as a line (spec research-workbench, slice 6). With no scans it is the empty axis. */
export function SignalChart({ theme, label }: { theme?: RadarTheme; label: string }) {
  const points = theme?.history ?? [];
  const max = Math.max(1, ...points.map((p) => p.mention_count));
  const x = (i: number) => (points.length < 2 ? W / 2 : PAD + (i * (W - 2 * PAD)) / (points.length - 1));
  const y = (v: number) => H - PAD - (v / max) * (H - 2 * PAD);
  return (
    <svg className="signal-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Signals of ${label}`}>
      <line x1={PAD} x2={W - PAD} y1={H - PAD} y2={H - PAD} className="signal-axis" />
      {points.length > 0 && <polyline className="signal-line" points={points.map((p, i) => `${x(i)},${y(p.mention_count)}`).join(" ")} fill="none" />}
      {points.map((p, i) => (
        <circle key={p.period} className="signal-dot" cx={x(i)} cy={y(p.mention_count)} r={3}>
          <title>{`${p.period}: ${p.mention_count} mentions`}</title>
        </circle>
      ))}
      {points.length === 0 && <text className="signal-empty" x={W / 2} y={H / 2} textAnchor="middle">No scans of this theme yet</text>}
    </svg>
  );
}
