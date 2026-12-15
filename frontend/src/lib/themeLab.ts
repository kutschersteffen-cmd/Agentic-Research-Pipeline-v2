import type { RadarFlag, RadarTheme, Taxonomy } from "../types.ts";

// Theme Lab's Themes and Candidates lists (spec research-workbench, slice 6).

/** The newest version of each taxonomy, in the order the API gave them. */
export function latestThemes(taxonomies: Taxonomy[]): Taxonomy[] {
  const newest = new Map<string, Taxonomy>();
  for (const t of taxonomies) {
    const have = newest.get(t.taxonomy_id);
    if (!have || t.version > have.version) newest.set(t.taxonomy_id, t);
  }
  return [...newest.values()];
}

const FLAG_RANK: Record<RadarFlag, number> = { accelerating: 0, rising: 1, new: 2, steady: 3, cooling: 4 };

/** The radar's themes with the flagged ones (accelerating, rising, new) first, each group by burst. */
export function flaggedFirst(themes: RadarTheme[]): RadarTheme[] {
  return [...themes].sort((a, b) => FLAG_RANK[a.flag] - FLAG_RANK[b.flag] || b.burst - a.burst);
}

/** The radar series that belongs to a theme: the one with the same name. */
export const signalOf = (name: string, themes: RadarTheme[]): RadarTheme | undefined =>
  themes.find((t) => t.label.trim().toLowerCase() === name.trim().toLowerCase());
