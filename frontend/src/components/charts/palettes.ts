import type { CSSProperties } from "react";

/** The eight colour palettes of the widgets: six colours each, the last one for what is left over. */
export const PALETTES = {
  "App": ["#2A6FBB", "#D1495B", "#1F8A70", "#8B5FBF", "#A8741A", "#7D8CA0"],
  "Lavender Press": ["#7C63FF", "#E2492C", "#C04BD9", "#3F7D8C", "#A8741A", "#8B8B9A"],
  "Newsprint": ["#2C4F8C", "#B23A1E", "#8C6A1C", "#3E7A6B", "#7A4E86", "#8A8A84"],
  "Night Edition": ["#8FA2FF", "#FF7A59", "#E58AF0", "#3FB8A6", "#C99A3B", "#8F96AD"],
  "Gazette Mono": ["#4A4A4A", "#8C8C8C", "#6B6B6B", "#A8A8A8", "#2E2E2E", "#BDBDBD"],
  "Swiss Poster": ["#1E4FD6", "#D7141A", "#808080", "#0E8A6A", "#8A4FC0", "#B0B0B0"],
  "Forest Ochre": ["#3B7A4B", "#A5432A", "#8F5B06", "#3F6F8F", "#7B5A86", "#8D8F80"],
  "Riso Pastel": ["#0074BE", "#D6246E", "#007F78", "#8059C0", "#A8741A", "#8A93A0"],
} as const;
export type PaletteName = keyof typeof PALETTES;

const READABLE_ON_BOTH: PaletteName[] = ["App", "Night Edition"];

const channels = (color: string) => [1, 3, 5].map((at) => parseInt(color.slice(at, at + 2), 16));

/** The contrast of white text on the colour (WCAG 2). */
export function contrastWithWhite(color: string): number {
  const [r, g, b] = channels(color).map((c) => c / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05);
}

/** The colour, darkened in small steps until white text on it is readable (4.5 : 1). */
function underWhiteText(color: string): string {
  if (contrastWithWhite(color) >= 4.5) return color;
  return underWhiteText(`#${channels(color).map((c) => Math.floor(c * 0.96).toString(16).padStart(2, "0")).join("")}`);
}

/** The CSS variables the widget charts read: `--c0` to `--c5` for shapes on the page ground, lighter on the dark theme where
 * the palette needs it, and `--d0` to `--d5` for areas that carry white text, the same on both themes. */
export function paletteStyle(name: PaletteName): CSSProperties {
  const colors = PALETTES[name].flatMap((color, i) => [
    [`--c${i}`, READABLE_ON_BOTH.includes(name) ? color : `light-dark(${color}, color-mix(in oklab, ${color} 68%, white))`],
    [`--d${i}`, underWhiteText(color)],
  ]);
  return Object.fromEntries(colors) as CSSProperties;
}
