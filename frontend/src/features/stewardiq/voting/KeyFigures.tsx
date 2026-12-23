import { totals, type Selected } from "./cube";
import type { Widget } from "./layouts";
import { count, percent } from "./names";

export const KEY_FIGURES = ["Meetings", "Items voted", "Against management", "Share against", "Fund votes"] as const;

export function KeyFigures({ widget, selected }: { widget: Widget; selected: Selected }) {
  const c = totals(selected);
  const values: Record<(typeof KEY_FIGURES)[number], string> = {
    "Meetings": count(c.meetings), "Items voted": count(c.items), "Against management": count(c.against), "Share against": c.items ? percent((100 * c.against) / c.items) : "–", "Fund votes": count(c.fundVotes),
  };
  const shown = KEY_FIGURES.filter((name) => !widget.hide.includes(name));
  if (!shown.length) return <p className="wg-note">Every figure is hidden. Choose one under Edit widget.</p>;
  return (
    <dl className="va-figures">
      {shown.map((name) => <div key={name}><dt>{name}</dt><dd>{values[name]}</dd>{name === "Fund votes" && <dd className="va-hint">funds × meetings</dd>}</div>)}
    </dl>
  );
}
