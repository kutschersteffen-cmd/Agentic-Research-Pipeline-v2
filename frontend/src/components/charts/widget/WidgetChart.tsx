import { memo, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useChartWidth } from "../../../lib/useChartWidth";
import "../../../styles/widgets.css";
import { Bars, Diverging, Line, Ranking } from "./bars";
import { asDrawn, drawable, type Figure, type WidgetChartType } from "./figure";
import { Heatmap, SmallMultiples } from "./grids";
import type { Drawing } from "./marks";
import { Stacked, Wholes } from "./parts";
import { Scatter } from "./scatter";
import { Treemap } from "./treemap";

const DRAW: Record<WidgetChartType, (d: Drawing) => ReactNode> = {
  bar: (d) => <Bars {...d} />,
  line: (d) => <Line {...d} />,
  ranking: (d) => <Ranking {...d} />,
  lollipop: (d) => <Ranking {...d} dots />,
  donut: (d) => <Wholes {...d} as="donut" />,
  waffle: (d) => <Wholes {...d} as="waffle" />,
  treemap: (d) => <Treemap {...d} />,
  scatter: (d) => <Scatter {...d} />,
  stacked: (d) => <Stacked {...d} />,
  heatmap: (d) => <Heatmap {...d} />,
  small: (d) => <SmallMultiples {...d} />,
  diverging: (d) => <Diverging {...d} />,
};

/** The drawing alone. Memoised: the tip follows the pointer, the drawing stays. */
export const Picture = memo(function Picture({ type: chosen, figure, width, values }: Drawing & { type: WidgetChartType }) {
  const type = drawable(chosen, figure);
  const drawn = asDrawn(type, figure);
  const empty = drawn.rows.every((r) => [...r.values, ...(r.dots ?? [])].every((v) => v === null));
  return empty ? <p className="wg-note">Nothing to show.</p> : DRAW[type]({ figure: drawn, width, values });
});

type Tip = { text: string; x: number; y: number };

/** The text of a mark beside the pointer, or below the mark when it has the keyboard focus. */
function TipBox({ tip }: { tip: Tip }) {
  const left = Math.max(6, Math.min(tip.x + 14, window.innerWidth - 308)); // the box is at most 300 px wide
  const above = tip.y > window.innerHeight - 90;
  return createPortal(
    <div className="wg-tip" aria-hidden="true" style={{ left, ...(above ? { bottom: window.innerHeight - tip.y + 10 } : { top: tip.y + 16 }) }}>{tip.text}</div>,
    document.body,
  );
}

/** Draws the figure of a widget: hand-drawn SVG at the real width of its place, without a chart library. The voting screens
 * keep their own drawing in `../charts.tsx`. The colours come from the CSS variables of `../palettes.ts`. */
export function WidgetChart({ type, figure, values = true }: { type: WidgetChartType; figure: Figure; values?: boolean }) {
  const [place, width] = useChartWidth(1600, 240);
  const [tip, setTip] = useState<Tip | null>(null);
  return (
    <div className="wg-chart" ref={place}
      onPointerMove={(e) => {
        const text = (e.target as Element).closest("[data-tip]")?.getAttribute("data-tip");
        setTip(text ? { text, x: e.clientX, y: e.clientY } : null);
      }}
      onPointerLeave={() => setTip(null)}
      onFocus={(e) => {
        const mark = e.target.querySelector("[data-tip]");
        const at = mark?.getBoundingClientRect();
        setTip(mark && at ? { text: mark.getAttribute("data-tip")!, x: at.left, y: at.bottom - 10 } : null);
      }}
      onBlur={() => setTip(null)}>
      <Picture type={type} figure={figure} width={width} values={values} />
      {tip && <TipBox tip={tip} />}
    </div>
  );
}
