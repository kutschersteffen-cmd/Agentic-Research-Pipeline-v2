/** Where the dots of a funnel lie. A stage is an area `length` long and `across` wide; the dots fill it and narrow towards the right, as wide as the share of the companies that are left. */
export type Dot = { x: number; y: number; /** half the width of the funnel at this x */ half: number; /** 0 = the middle, higher = further out: who leaves first */ rank: number };
export type Lay = { dots: Dot[]; size: number };

/** The same number every time: the pictures must not change from one visit to the next. */
export const seeded = (k: number): number => {
  const x = Math.sin(k * 127.1 + 3.7) * 43758.5453;
  return x - Math.floor(x);
};

const MAX_SIZE = 12;

/**
 * `into` dots come in, the first `goOn` of them go on. `total` is the most dots a funnel of this picture holds (the first stage), so that
 * a stage with a tenth of the dots is a tenth as wide. Dots nearest the middle line go on; the outer ones are the ones that drop out.
 */
export function layDots(into: number, goOn: number, length: number, across: number, total: number): Lay {
  if (into <= 0 || length <= 0 || across <= 0) return { dots: [], size: 2 };
  const wide = Math.max(1, (into / total) * across / 2);
  const narrow = Math.max(1, (goOn / total) * across / 2);
  const halfAt = (x: number) => {
    const u = Math.max(0, Math.min(1, (x / length - 0.2) / 0.7));
    return wide + (narrow - wide) * u * u * (3 - 2 * u);
  };
  let size = Math.min(MAX_SIZE, Math.sqrt(length * (wide + narrow) / into) * 1.05);
  let points: Dot[] = [];
  for (let attempt = 0; attempt < 90; attempt++) {
    points = [];
    let column = 0;
    for (let x = size / 2; x <= length - size * 0.3; x += size * 0.9, column++) {
      const half = halfAt(x);
      const rows = Math.max(1, Math.round((2 * half) / size));
      for (let r = 0; r < rows; r++) points.push({ x, y: (r - (rows - 1) / 2 + (rows > 1 ? (column % 2 ? 0.2 : -0.2) : 0)) * size, half, rank: 0 });
    }
    if (points.length >= into) break;
    size *= 0.97;
  }
  const spread = (d: Dot) => Math.abs(d.y) / (d.half + size / 2);
  const kept = points.length > into
    ? points.map((d) => [d, wide === narrow ? d.x * 1e4 + Math.abs(d.y) : spread(d)] as const).sort((a, b) => a[1] - b[1]).slice(0, into).map((d) => d[0])
    : points;
  return { dots: kept.map((d, k) => ({ ...d, rank: spread(d) + seeded(k + 5) * 0.12 })).sort((a, b) => a.rank - b.rank), size };
}
