// The agent mark's geometry (docs/superpowers/specs/2026-12-12-orb-drawn.md, slice 2): a hairline drawing of the
// Orb in three sizes. Numbers come from assets/orb-drawn/agent-mark-reference.js; the viewBox is 200 × 200.

export type MarkSize = 56 | 24 | 16;
export type PartKind = "silhouette" | "ring-arc" | "band" | "orbit" | "dashed-orbit" | "arc" | "dashed-circle" | "circle" | "iris" | "core";

/** One drawn part: a circle (`r`), an ellipse (`rx`, `ry`, `rot` degrees) or a path (`d`), at `opacity`. */
export interface MarkPart {
  kind: PartKind;
  opacity: number;
  dash?: string;
  r?: number;
  rx?: number;
  ry?: number;
  rot?: number;
  d?: string;
}

interface Recipe {
  strokePx: number;
  ringArcs: boolean;
  bands: number;
  dashedOrbit: boolean;
  arcs: boolean;
  dashedCircle: boolean;
  circles: number[];
  iris: number | null;
}

const RECIPES: Record<MarkSize, Recipe> = {
  56: { strokePx: 1, ringArcs: true, bands: 3, dashedOrbit: true, arcs: true, dashedCircle: true, circles: [36], iris: 20 },
  24: { strokePx: 1.2, ringArcs: false, bands: 2, dashedOrbit: false, arcs: true, dashedCircle: false, circles: [], iris: 18 },
  16: { strokePx: 1.2, ringArcs: false, bands: 1, dashedOrbit: false, arcs: false, dashedCircle: false, circles: [42], iris: null },
};

const RING_ARCS: [number, number][] = [[-150, -104], [-38, -6], [110, 150]];
const BAND_RY = [30, 26, 22];
const ARCS: [number, number][] = [[15, 140], [205, 285]];

const onCircle = (r: number, deg: number) => {
  const a = (deg * Math.PI) / 180;
  return `${(100 + r * Math.cos(a)).toFixed(1)} ${(100 + r * Math.sin(a)).toFixed(1)}`;
};
const arc = (r: number, from: number, to: number) => `M${onCircle(r, from)}A${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${onCircle(r, to)}`;

/** The parts of the mark at `size`, back to front, and the line width in screen pixels. */
export function agentMarkParts(size: MarkSize): { strokePx: number; parts: MarkPart[] } {
  const c = RECIPES[size];
  const parts: MarkPart[] = [{ kind: "silhouette", r: 94, opacity: 0.9 }];
  if (c.ringArcs) RING_ARCS.forEach(([a, b]) => parts.push({ kind: "ring-arc", d: arc(89, a, b), opacity: 0.75 }));
  BAND_RY.slice(0, c.bands).forEach((ry, i) => parts.push({ kind: "band", rx: 90 - i * 2, ry, rot: -16, opacity: i ? 0.6 : 0.95 }));
  parts.push({ kind: "orbit", rx: 84, ry: 26, rot: 54, opacity: 0.7 });
  if (c.dashedOrbit) parts.push({ kind: "dashed-orbit", rx: 74, ry: 40, rot: 118, opacity: 0.55, dash: "22 8 6 8" });
  if (c.arcs) {
    parts.push({ kind: "arc", d: arc(64, ARCS[0][0], ARCS[0][1]), opacity: 0.7 });
    parts.push({ kind: "arc", d: arc(64, ARCS[1][0], ARCS[1][1]), opacity: 0.6 });
  }
  if (c.dashedCircle) parts.push({ kind: "dashed-circle", r: 52, opacity: 0.6, dash: "24 8 6 8" });
  c.circles.forEach((r, i) => parts.push({ kind: "circle", r, opacity: 0.4 + 0.1 * i }));
  if (c.iris) parts.push({ kind: "iris", r: c.iris, opacity: 0.95 });
  parts.push({ kind: "core", r: Math.max(1.3, c.strokePx * 1.1) * (200 / size), opacity: 1 });
  return { strokePx: c.strokePx, parts };
}
