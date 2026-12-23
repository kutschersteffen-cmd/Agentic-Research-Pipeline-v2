import type { RadarFlag, RadarTheme } from "../types.ts";

const FLAG_RANK: Record<RadarFlag, number> = { accelerating: 0, rising: 1, new: 2, steady: 3, cooling: 4 };

/** The radar's themes with the flagged ones (accelerating, rising, new) first, each group by burst. */
export function flaggedFirst(themes: RadarTheme[]): RadarTheme[] {
  return [...themes].sort((a, b) => FLAG_RANK[a.flag] - FLAG_RANK[b.flag] || b.burst - a.burst);
}
