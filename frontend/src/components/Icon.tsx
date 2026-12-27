import { ICONS, PAGE_ICONS, pageColor, RUN_ICONS, type IconName } from "../lib/icons";

/** An icon beside its word. It is decoration for a screen reader: a control without a word needs its own `aria-label` and `title`. */
export function Icon({ name }: { name: IconName }) {
  const Drawing = ICONS[name];
  return <Drawing className="icon" size={16} strokeWidth={1.5} absoluteStrokeWidth aria-hidden="true" />;
}

/** The icon in front of a page's name in a pane or a tab bar. */
export function PageIcon({ page }: { page: string }) {
  const name = PAGE_ICONS[page];
  return name ? <Icon name={name} /> : null;
}

/** The icon of a page in a left pane: in the page's own colour. The link's `data-state` puts the status dot on it. */
export function PaneIcon({ page }: { page: string }) {
  return <span className="wb-page-icon" style={{ color: pageColor(page) }}><PageIcon page={page} /></span>;
}

/** The icon in front of the kind of a run in a table. */
export function RunIcon({ type }: { type: string }) {
  const name = RUN_ICONS[type];
  return name ? <Icon name={name} /> : null;
}
