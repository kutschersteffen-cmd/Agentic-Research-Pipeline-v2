import { useId } from "react";
import { BLACK_HOLE_MARK } from "../lib/blackHoleMark";

export type MarkSize = 16 | 24 | 56;

const MATTER_STOPS = ["--hole-1", "--hole-2", "--hole-3", "--hole-4", "--hole-5"];

/** The drawing inside a 24 x 24 box, without the `svg`; `sweep` adds the turning light (the landing picture's still goes without it). */
export function MarkDrawing({ size, working, sweep }: { size: MarkSize; working: boolean; sweep: boolean }) {
  const { x, y, r, ring, gap, front, under } = BLACK_HOLE_MARK[size];
  const uid = useId().replace(/:/g, "");
  const id = (name: string) => `${uid}-${name}`;
  const ref = (name: string) => `url(#${id(name)})`;
  const matter = working ? "var(--arp-run)" : ref("matter");
  const cut = { fill: "#000", stroke: "#000", strokeWidth: 2 * gap, fillRule: "evenodd" as const };
  const area = { maskUnits: "userSpaceOnUse" as const, x: 0, y: 0, width: 24, height: 24 };
  // The matter's three shapes; in the sweep's mask the same shapes are painted white.
  const sweepShapes = (paint: string) => (
    <>
      <path className="under" d={under} fill={paint} fillRule="evenodd" mask={ref("under")} />
      <circle className="ring" cx={x} cy={y} r={r} fill="none" stroke={paint} strokeWidth={ring} mask={ref("ring")} />
      <path d={front} fill={paint} fillRule="evenodd" />
    </>
  );
  return (
    <>
      <defs>
        {!working && (
          <linearGradient id={id("matter")} gradientUnits="userSpaceOnUse" x1={2} y1={0} x2={22} y2={0}>
            {MATTER_STOPS.map((v, i) => <stop key={v} offset={i / 4} stopColor={`var(${v})`} />)}
          </linearGradient>
        )}
        <mask id={id("under")} {...area}>
          <rect width={24} height={24} fill="#fff" />
          <circle cx={x} cy={y} r={r + ring / 2 + gap} fill="#000" />
          <path d={front} {...cut} />
        </mask>
        <mask id={id("ring")} {...area}>
          <rect width={24} height={24} fill="#fff" />
          <path d={front} {...cut} />
        </mask>
        {sweep && (
          <>
            <radialGradient id={id("sweep")}>
              <stop offset={0} stopColor="var(--hole-sweep)" />
              <stop offset={0.3} stopColor="var(--hole-sweep)" />
              <stop offset={1} stopColor="var(--hole-sweep)" stopOpacity={0} />
            </radialGradient>
            <mask id={id("sweepmask")} {...area}>
              {sweepShapes("#fff")}
            </mask>
          </>
        )}
      </defs>
      <path className="under" d={under} fill={matter} fillRule="evenodd" mask={ref("under")} />
      <circle className="core" cx={x} cy={y} r={r} fill="var(--hole-core)" />
      <circle className="ring" cx={x} cy={y} r={r} fill="none" stroke={matter} strokeWidth={ring} mask={ref("ring")} />
      <path className="front" d={front} fill={matter} fillRule="evenodd" />
      {sweep && (
        <g mask={ref("sweepmask")}>
          <g className="sweep">
            <circle cx={x + 11} cy={y} r={13} fill={ref("sweep")} />
          </g>
        </g>
      )}
    </>
  );
}

/**
 * The Orb as a small black hole (spec black-hole-orb, DESIGN.md "The agent mark"): a black core, a ring of light, the
 * disk in front and its light bent over the top. Idle the matter is red on the left and blue on the right and nothing
 * moves; while an agent works all of it takes the run colour and one soft light sweeps round the core. Never amber.
 * With a `label` the drawing is an image; without one it is decoration for screen readers.
 */
export function OrbMark({ size, working = false, label, className }: { size: MarkSize; working?: boolean; label?: string; className?: string }) {
  const a11y = label ? { role: "img", "aria-label": label } : { "aria-hidden": true as const };
  return (
    <svg className={[className, working && "work"].filter(Boolean).join(" ") || undefined} viewBox="0 0 24 24" width={size} height={size} {...a11y}>
      <MarkDrawing size={size} working={working} sweep={working} />
    </svg>
  );
}
