import { useEffect, useRef, useState } from "react";
import { formatCompact, formatValue } from "../lib/portfolioAnalytics";

/** The drawn width of the box, so labels stay body-sized instead of scaling with a viewBox. */
function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(Math.round(el.clientWidth) || 640));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [box, width];
}

/** The value range of an axis: from 0 (or the lowest value, when negative) to the highest, never empty. */
function range(values: number[]): [number, number] {
  const lo = Math.min(0, ...values);
  const hi = Math.max(1 + lo, ...values);
  return [lo, hi];
}

const H = 300;
const PAD = { l: 64, r: 16, t: 12, b: 40 };
// no blue (the agent colour) and no amber (a person must act)
const INK = ["var(--arp-fill)", "var(--arp-ink)", "var(--arp-ink2)", "var(--arp-green)", "var(--arp-segLine)"];

/** Axis lines and the end labels of both axes; the plot area maps data to pixels with `x` and `y`. */
function Frame({ width, xLabel, yLabel, xMax, yMax, yMin, children }: { width: number; xLabel: string; yLabel: string; xMax: string; yMax: string; yMin: string; children: React.ReactNode }) {
  return (
    <>
      <line x1={PAD.l} y1={H - PAD.b} x2={width - PAD.r} y2={H - PAD.b} stroke="var(--arp-segEdge)" />
      <line x1={PAD.l} y1={PAD.t} x2={PAD.l} y2={H - PAD.b} stroke="var(--arp-segEdge)" />
      <text x={PAD.l - 6} y={PAD.t + 10} textAnchor="end" className="chart-tick">{yMax}</text>
      <text x={PAD.l - 6} y={H - PAD.b} textAnchor="end" className="chart-tick">{yMin}</text>
      {xMax && <text x={width - PAD.r} y={H - PAD.b + 16} textAnchor="end" className="chart-tick">{xMax}</text>}
      <text x={PAD.l} y={H - 6} className="chart-axis">{xLabel}</text>
      <text x={PAD.l} y={PAD.t - 2} className="chart-axis">{yLabel}</text>
      {children}
    </>
  );
}

export function ScatterChart({ points, xLabel, yLabel }: { points: { label: string; x: number; y: number }[]; xLabel: string; yLabel: string }) {
  const [box, width] = useWidth();
  const [xMin, xMax] = range(points.map((p) => p.x));
  const [yMin, yMax] = range(points.map((p) => p.y));
  const px = (v: number) => PAD.l + ((v - xMin) / (xMax - xMin)) * (width - PAD.l - PAD.r - 40);
  const py = (v: number) => H - PAD.b - ((v - yMin) / (yMax - yMin)) * (H - PAD.b - PAD.t - 12);
  return (
    <div ref={box} className="analytics-chart">
      <svg width={width} height={H} role="img" aria-label={`${yLabel} against ${xLabel}, ${points.length} points`}>
        <Frame width={width} xLabel={xLabel} yLabel={yLabel} xMax={formatCompact(xMax)} yMax={formatCompact(yMax)} yMin={formatCompact(yMin)}>
          {points.map((p) => (
            <g key={p.label}>
              <circle cx={px(p.x)} cy={py(p.y)} r={4} fill="var(--arp-fill)">
                <title>{`${p.label}: ${formatValue(p.x)}, ${formatValue(p.y)}`}</title>
              </circle>
              {points.length <= 25 && (px(p.x) > width * 0.6
                ? <text x={px(p.x) - 7} y={py(p.y) + 4} textAnchor="end" className="chart-tick">{p.label}</text>
                : <text x={px(p.x) + 7} y={py(p.y) + 4} className="chart-tick">{p.label}</text>)}
            </g>
          ))}
        </Frame>
      </svg>
    </div>
  );
}

export function LineChart({ labels, points, unit }: { labels: Record<string, string>; points: { as_of: string; values: Record<string, number | null> }[]; unit: string | null }) {
  const [box, width] = useWidth();
  const ids = Object.keys(labels);
  const all = points.flatMap((p) => ids.map((id) => p.values[id]).filter((v): v is number => v !== null));
  const [yMin, yMax] = range(all);
  const plotW = width - PAD.l - PAD.r - 120;
  const px = (i: number) => PAD.l + (points.length < 2 ? 0 : (i / (points.length - 1)) * plotW);
  const py = (v: number) => H - PAD.b - ((v - yMin) / (yMax - yMin)) * (H - PAD.b - PAD.t - 12);
  const first = points[0]?.as_of ?? "";
  const last = points.at(-1)?.as_of ?? "";
  return (
    <div ref={box} className="analytics-chart">
      <svg width={width} height={H} role="img" aria-label={`${ids.map((id) => labels[id]).join(", ")} over ${points.length} months`}>
        <Frame width={width} xLabel={`${first} to ${last}`} yLabel={unit ?? ""} xMax="" yMax={formatCompact(yMax)} yMin={formatCompact(yMin)}>
          {ids.map((id, n) => {
            const colour = INK[n % INK.length];
            const dots = points.flatMap((p, i) => (p.values[id] === null ? [] : [{ i, v: p.values[id] as number }]));
            // a missing month breaks the line instead of joining its neighbours
            const runs = dots.reduce<{ i: number; v: number }[][]>((acc, d) => {
              const run = acc.at(-1);
              if (run && run.at(-1)!.i === d.i - 1) run.push(d);
              else acc.push([d]);
              return acc;
            }, []);
            const end = dots.at(-1);
            return (
              <g key={id}>
                {runs.map((run) => (
                  <polyline key={run[0].i} fill="none" stroke={colour} strokeWidth={2} points={run.map((d) => `${px(d.i)},${py(d.v)}`).join(" ")} />
                ))}
                {dots.map((d) => <circle key={d.i} cx={px(d.i)} cy={py(d.v)} r={3} fill={colour}><title>{`${labels[id]}, ${points[d.i].as_of}: ${formatValue(d.v)}`}</title></circle>)}
                {end && <text x={px(end.i) + 8} y={py(end.v) + 4} className="chart-tick" style={{ fill: colour }}>{labels[id]}</text>}
              </g>
            );
          })}
        </Frame>
      </svg>
    </div>
  );
}
