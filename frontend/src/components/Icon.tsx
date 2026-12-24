import { ICONS, PAGE_ICONS, RUN_ICONS, type IconName } from "../lib/icons";

/** An icon beside its word. It is decoration for a screen reader: a control without a word needs its own `aria-label` and `title`. */
export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  const Drawing = ICONS[name];
  return <Drawing className="icon" size={size} strokeWidth={1.5} absoluteStrokeWidth aria-hidden="true" />;
}

/** The icon in front of a page's name in a pane or a tab bar. */
export function PageIcon({ page }: { page: string }) {
  const name = PAGE_ICONS[page];
  return name ? <Icon name={name} /> : null;
}

/** The icon in front of the kind of a run in a table. */
export function RunIcon({ type }: { type: string }) {
  const name = RUN_ICONS[type];
  return name ? <Icon name={name} /> : null;
}
