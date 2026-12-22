import { createElement } from "react";
import { LINE_ICONS, type IconEl, type LineIconName } from "../lib/lineIcons";

/** Every status icon is amber (the person must act); everything else takes the ink. */
const AMBER = "var(--arp-amber)";

const draw = (els: IconEl[], stroke: string, accent: boolean) =>
  els.map(([tag, attrs, filled], i) =>
    createElement(tag, {
      key: i,
      ...attrs,
      className: [accent && "acc", filled && "fl"].filter(Boolean).join(" ") || undefined,
      stroke,
      fill: filled ? "var(--arp-ink2)" : undefined,
    }),
  );

/**
 * A line icon (spec linear-a-brand): 24-unit grid, a quiet base in `--arp-ink2` and one accent element in `--arp-ink`.
 * The line is 1.5 px on screen at every size. `lit` turns the accent amber (the Inbox when something waits).
 */
export function LineIcon({ name, size, lit = false }: { name: LineIconName; size: number; lit?: boolean }) {
  const icon = LINE_ICONS[name];
  const accent = lit || name === "Waiting" ? AMBER : "var(--arp-ink)";
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      strokeWidth={(1.5 * 24) / size}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {draw(icon.base, "var(--arp-ink2)", false)}
      {draw(icon.accent, accent, true)}
    </svg>
  );
}
