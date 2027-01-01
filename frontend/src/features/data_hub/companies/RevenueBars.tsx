import type { CSSProperties } from "react";
import type { S } from "../../../types";
import { AXIS_LABEL, SEGMENT_UNIT, inBillions, pctText, segmentName, storedText, valueText } from "./ledgerFormat";
import "./companyOverview.css";
import { GAP } from "../../../lib/gap";

const LINES_WITHOUT_SCROLL = 10;

/** Where the revenue comes from: one list per breakdown, each line with its amount, its share and a bar of that share. */
export function RevenueBars({ axes, limit }: { axes: S["SegmentsContent"]["axes"]; limit?: number }) {
  return (
    <div className="ov-bars">
      {axes.map(({ axis, fy, items }) => {
        const billions = items.some((i) => inBillions([i.value], i.unit ?? SEGMENT_UNIT));
        const lines = items.slice(0, limit);
        return (
          <section key={axis}>
            <h3>{AXIS_LABEL[axis] ?? `By ${axis}`}{fy != null && `, FY${fy}`}</h3>
            <ul className={lines.length > LINES_WITHOUT_SCROLL ? "scroll-box" : undefined}>
              {lines.map((i) => (
                <li key={i.name} style={{ "--share": `${Math.min(100, Math.max(0, i.share_pct ?? 0))}%` } as CSSProperties}>
                  <span>{segmentName(i.name, axis)}</span>
                  <span className="mono" title={storedText(i.value, i.unit ?? SEGMENT_UNIT)}>
                    {[valueText(i.value, i.unit ?? SEGMENT_UNIT, billions), i.share_pct != null && pctText(i.share_pct)].filter(Boolean).join(GAP)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
