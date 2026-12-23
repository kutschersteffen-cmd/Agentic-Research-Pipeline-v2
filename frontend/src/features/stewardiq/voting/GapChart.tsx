import { ChartPlace } from "../../../components/charts/widget/WidgetChart";
import type { Figure } from "../../../components/charts/widget/figure";
import { Label, Legend, RowMarks, Svg, Value, labelWidth, seriesColor } from "../../../components/charts/widget/marks";
import { ticks } from "../../../components/charts/widget/text";
import { points } from "./names";

const ROW = 40;
const GAP_COLUMN = 92;

/** Two dots per row on one axis with a line between them, and the distance in points at the end. The first series is the filled dot.
 * The axis stays in place while the rows scroll. */
export function GapChart({ figure }: { figure: Figure }) {
  const { rows, series, format, title } = figure;
  return (
    <>
      <div className="va-round"><Legend names={series.map((s) => s.name)} color={(j) => (j ? `radial-gradient(circle, var(--arp-ground) 40%, ${seriesColor(figure, j)} 45%)` : seriesColor(figure, j))} /></div>
      <ChartPlace>
        {(width) => {
          const left = labelWidth(width, rows.map((r) => r.label));
          const marks = ticks(figure.max ?? Math.max(30, ...rows.flatMap((r) => r.values.map((v) => v ?? 0))));
          const end = marks[marks.length - 1];
          const x = (v: number) => left + 12 + (v / end) * (width - left - 24 - GAP_COLUMN);
          const written = width < 560 ? marks.filter((_, i) => i % 2 === 0) : marks;
          return (
            <>
              <Svg title="Axis" width={width} height={24}>
                {written.map((t) => <text key={t} x={x(t)} y={16} textAnchor="middle">{`${t}%`}</text>)}
                <text x={width} y={16} textAnchor="end">Gap, points</text>
              </Svg>
              <div className="va-gaps" tabIndex={0} role="region" aria-label={title}>
                <Svg title={title} width={width} height={rows.length * ROW}>
                  {marks.map((t) => <line key={t} className="wg-axis" x1={x(t)} x2={x(t)} y1={0} y2={rows.length * ROW} />)}
                  {rows.map((row, i) => {
                    const y = (i + 0.5) * ROW;
                    const [ours, other] = row.values.map((v) => v ?? 0);
                    return (
                      <RowMarks figure={figure} key={row.key} row={row} area={[0, i * ROW, width, ROW]}>
                        <Label x={left - 6} y={y} text={row.label} max={left - 10} anchor="end" />
                        <g data-tip={`${row.label}\n${series.map((s, j) => `${s.name} ${format(row.values[j] ?? 0)}`).join("\n")}`}>
                          <rect x={left} y={i * ROW} width={width - left} height={ROW} fill="transparent" />
                          <line className="va-gap-line" x1={x(other)} x2={x(ours)} y1={y} y2={y} />
                          <circle className="va-gap-other" cx={x(other)} cy={y} r={6} stroke={seriesColor(figure, 1)} />
                          <circle cx={x(ours)} cy={y} r={7} fill={seriesColor(figure, 0)} />
                        </g>
                        <Value x={width} y={y + 5} anchor="end">{points(ours - other)}</Value>
                      </RowMarks>
                    );
                  })}
                </Svg>
              </div>
            </>
          );
        }}
      </ChartPlace>
    </>
  );
}
