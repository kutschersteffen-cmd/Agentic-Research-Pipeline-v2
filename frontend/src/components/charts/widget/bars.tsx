import { written, type Figure, type FigureRow } from "./figure";
import { Box, Label, RowMarks, SeriesLegend, Svg, Value, labelWidth, largest, partColor, present, seriesColor, tipOf, type Drawing } from "./marks";
import { ReadingBox, ReadingMark, readingText, useReading } from "./reading";
import { isCut, textWidth, ticks } from "./text";

/** Charts with one bar, dot or line per value: ranking, lollipop, bars, line and diverging. */

const widestValue = ({ rows, ...figure }: Figure, format = figure.format) => Math.max(...rows.flatMap((r) => present(r.values)).map((v) => textWidth(format(v))));

export function Ranking({ figure, width, values, dots = false }: Drawing & { dots?: boolean }) {
  const { rows, series, title } = figure;
  const many = series.length > 1;
  const rowHeight = many ? 14 + series.length * 15 : rows.length > 9 ? 32 : 36;
  const barHeight = many ? 12 : rowHeight - 14;
  const left = labelWidth(width, rows.map((r) => r.label));
  const max = largest(figure);
  const plot = width - left - Math.max(...rows.flatMap((r) => r.values.map((_, j) => textWidth(written(figure, r, j))))) - 20;
  return (
    <>
      <SeriesLegend figure={figure} />
      <Svg title={title} width={width} height={rows.length * rowHeight}>
        {rows.map((row, i) => (
          <RowMarks figure={figure} key={row.key} row={row} area={[0, i * rowHeight, width, rowHeight]}>
            <Label x={left - 12} y={(i + 0.5) * rowHeight} text={row.label} max={left - 14} anchor="end" />
            {row.values.map((v, j) => {
              const y = i * rowHeight + 7 + (many ? j * 15 : 0);
              const middle = y + barHeight / 2;
              if (v === null) return <Value key={j} x={left} y={middle + 5}>{written(figure, row, j)}</Value>;
              const end = left + (v === 0 ? 0 : Math.max(2, (v / max) * plot));
              const mark = j === 0 && row.target !== undefined ? left + (row.target / max) * plot : null;
              const color = many || row.color === undefined ? seriesColor(figure, j) : partColor(row.color);
              return (
                <g key={j}>
                  {dots ? (
                    <>
                      <line x1={left} x2={end} y1={middle} y2={middle} stroke={color} strokeWidth={2} />
                      <circle cx={end} cy={middle} r={many ? 5 : 6} fill={color} data-tip={tipOf(figure, row, j)} />
                    </>
                  ) : <Box x={left} y={y} width={end - left} height={barHeight} fill={color} tip={tipOf(figure, row, j)} />}
                  {mark && <line x1={mark} x2={mark} y1={y - 4} y2={y + barHeight + 4} stroke="var(--arp-ink)" strokeWidth={2} />}
                  {values && <Value x={Math.max(end, mark ?? 0) + (dots ? 12 : 8)} y={middle + 5}>{written(figure, row, j)}</Value>}
                </g>
              );
            })}
          </RowMarks>
        ))}
      </Svg>
    </>
  );
}

const HEIGHT = 260;
const TOP = 28;
const PLOT = HEIGHT - 64;

/** The value axis and the positions on it. A line may start above zero, bars never do; negative values take it below zero. */
const lowest = (figure: Figure) => Math.min(0, ...figure.rows.flatMap((r) => present(r.values)));
function axes(figure: Figure, width: number, from = 0) {
  const marks = ticks(largest(figure), from);
  const [low, high] = [marks[0], marks[marks.length - 1]];
  const left = Math.max(...marks.map((t) => textWidth(figure.format(t)))) + 12;
  const slot = (width - left) / figure.rows.length;
  return {
    marks, left, slot,
    x: (i: number) => left + slot * (i + 0.5),
    y: (v: number) => TOP + PLOT * (1 - (v - low) / (high - low)),
    base: TOP + PLOT,
    zero: TOP + PLOT * (1 - (0 - low) / (high - low)),
  };
}
type Axes = ReturnType<typeof axes>;

function AxisMarks({ figure, width, at }: { figure: Figure; width: number; at: Axes }) {
  const widest = Math.max(...figure.rows.map((r) => (figure.overTime ? textWidth(r.label) : Math.min(textWidth(r.label), at.slot - 8))));
  const every = Math.max(1, Math.ceil((widest + 8) / at.slot)); // points in time skip labels rather than overprint
  return (
    <>
      {at.marks.map((t) => (
        <g key={t}>
          <line className="wg-axis" x1={at.left} x2={width} y1={at.y(t)} y2={at.y(t)} />
          <text x={at.left - 10} y={at.y(t) + 5} textAnchor="end">{figure.format(t)}</text>
        </g>
      ))}
      {figure.rows.map((r, i) => i % every === 0 && (
        <Label key={r.key} x={at.x(i)} y={HEIGHT - 16} text={r.label} max={figure.overTime ? Infinity : at.slot - 8} anchor="middle" />
      ))}
    </>
  );
}

/** Columns, or a ranking when there are too many of them or a label would be cut. */
export function Bars(drawing: Drawing) {
  const { figure, width, values } = drawing;
  const { rows, series, format, title } = figure;
  if (!figure.overTime && (rows.length > 8 || rows.some((r) => r.target !== undefined) || rows.some((r) => isCut(r.label, (width - 70) / rows.length - 8)))) return <Ranking {...drawing} />;
  const at = axes(figure, width, lowest(figure));
  const many = series.length > 1;
  const bar = Math.min(many ? 40 * series.length : 64, at.slot * 0.8) / series.length;
  const short = figure.short ?? format;
  const numbered = values && widestValue(figure, short) < (many ? bar : at.slot); // all of them or none, so none hides behind the next bar
  return (
    <>
      <SeriesLegend figure={figure} />
      <Svg title={title} width={width} height={HEIGHT}>
        <AxisMarks figure={figure} width={width} at={at} />
        {rows.map((row, i) => (
          <RowMarks figure={figure} key={row.key} row={row} area={[at.x(i) - at.slot / 2, 20, at.slot, HEIGHT - 54]}>
            {row.values.map((v, j) => {
              if (v === null) return null;
              const x = at.x(i) + (j - series.length / 2) * bar;
              return (
                <g key={j}>
                  <Box x={x} y={Math.min(at.y(v), at.zero)} width={bar - (many ? 1 : 0)} height={Math.abs(at.zero - at.y(v))} fill={seriesColor(figure, j)} tip={tipOf(figure, row, j)} />
                  {numbered && <Value x={x + bar / 2} y={at.y(v) + (v < 0 ? 18 : -8)} anchor="middle">{short(v)}</Value>}
                </g>
              );
            })}
          </RowMarks>
        ))}
      </Svg>
    </>
  );
}

/** `reading`: the whole chart answers the pointer, the finger and the keyboard with one line and one box (`reading.tsx`), and a dot has no tip of its own. */
export function Line({ figure, width, values, reading = false }: Drawing) {
  const { rows, series, format, title } = figure;
  const solid = series.filter((s) => !s.dashed).length;
  const smallest = Math.min(...rows.flatMap((r) => present(r.values)));
  const at = axes(figure, width, smallest > largest(figure) / 2 && smallest < largest(figure) ? smallest : lowest(figure));
  const opens = rows.some((r) => r.onOpen);
  const aid = useReading(rows.length, { left: at.left, slot: at.slot, width }, opens);
  const picked = reading ? aid.at : null;
  const shown = picked ?? rows.length - 1;
  const chart = (
    <>
      <Svg title={title} width={width} height={HEIGHT}>
        <AxisMarks figure={figure} width={width} at={at} />
        {picked !== null && <ReadingMark x={at.x(picked)} label={rows[picked].label} top={TOP - 8} bottom={at.base + 6} y={HEIGHT - 16} />}
        {series.map(({ dashed }, j) => {
          const points = rows.flatMap((row, i) => { const v = row.values[j]; return v === null ? [] : [{ row, i, v, x: at.x(i), y: at.y(v) }]; });
          const last = points.length - 1;
          const peak = points.reduce((best, p, n) => (p.v > points[best].v ? n : best), 0);
          const labels = points.length < 8 ? null : [last, ...(series.length === 1 && last - peak > 2 ? [peak] : [])];
          /** The number of the lower of two lines stands below it, so the two do not overprint. */
          const below = (p: { row: FigureRow; v: number; y: number }) => p.row.values.some((v, k) => k !== j && !(solid > 1 && series[k].dashed) && v !== null && v > p.v) && p.y + 26 < at.base;
          const labelled = (n: number) => values && solid < 3 && (labels?.includes(n) ?? true);
          return (
            <g key={j}>
              <polyline fill="none" stroke={seriesColor(figure, j)} strokeWidth={2.5} strokeDasharray={dashed ? "6 5" : undefined} points={points.map((p) => `${p.x},${p.y}`).join(" ")} />
              {!dashed && points.map((p, n) => (
                <g key={p.row.key} data-at={p.i}>
                  <RowMarks figure={figure} row={p.row} area={[p.x - 14, p.y - 14, 28, 28]}>
                    <circle className="wg-dot" cx={p.x} cy={p.y} r={picked === p.i ? 7 : 5} fill={seriesColor(figure, j)} data-tip={reading ? undefined : tipOf(figure, p.row, j)} />
                    {labelled(n) && <Value x={p.x} y={p.y + (below(p) ? 24 : -12)} anchor={p.x + textWidth(format(p.v)) / 2 > width ? "end" : "middle"}>{format(p.v)}</Value>}
                  </RowMarks>
                </g>
              ))}
            </g>
          );
        })}
      </Svg>
      {picked !== null && <ReadingBox figure={figure} at={picked} x={at.x(picked)} width={width} scale={aid.scale} />}
    </>
  );
  return (
    <>
      <SeriesLegend figure={figure} />
      {reading ? (
        <div className="rl" data-on={picked !== null || undefined} {...aid.props}
          {...(opens ? {} : { "aria-label": `${title}, read point by point`, "aria-valuemin": 0, "aria-valuemax": rows.length - 1, "aria-valuenow": shown, "aria-valuetext": readingText(figure, shown) })}>
          {chart}
        </div>
      ) : chart}
    </>
  );
}

/** Two series back to back: the first to the left, the second to the right, on one scale. */
export function Diverging({ figure, width, values }: Drawing) {
  const { rows, format, title } = figure;
  const rowHeight = 36;
  const left = labelWidth(width, rows.map((r) => r.label));
  const room = widestValue(figure) + 12;
  const least = largest(figure) * 0.1;
  const [most0, most1] = [0, 1].map((j) => Math.max(...present(rows.map((r) => r.values[j])), least));
  const scale = (width - left - 2 * room) / (most0 + most1);
  const middle = left + room + most0 * scale;
  return (
    <>
      <SeriesLegend figure={figure} />
      <Svg title={title} width={width} height={rows.length * rowHeight}>
        <line className="wg-axis" x1={middle} x2={middle} y1={0} y2={rows.length * rowHeight} />
        {rows.map((row, i) => {
          const y = i * rowHeight;
          const text = (j: number) => { const v = row.values[j]; return row.text?.[j] ?? (v === null ? "–" : format(v)); };
          const [a, b] = row.values.map((v) => (v ?? 0) * scale);
          return (
            <RowMarks figure={figure} key={row.key} row={row} area={[0, y, width, rowHeight]}>
              <Label x={left - 12} y={y + rowHeight / 2} text={row.label} max={left - 14} anchor="end" />
              <Box x={middle - a - 1} y={y + 7} width={a} height={rowHeight - 14} fill={seriesColor(figure, 0)} tip={tipOf(figure, row, 0)} />
              <Box x={middle + 1} y={y + 7} width={b} height={rowHeight - 14} fill={seriesColor(figure, 1)} tip={tipOf(figure, row, 1)} />
              {values && <Value x={middle - a - 7} y={y + rowHeight / 2 + 5} anchor="end">{text(0)}</Value>}
              {values && <Value x={middle + b + 7} y={y + rowHeight / 2 + 5}>{text(1)}</Value>}
            </RowMarks>
          );
        })}
      </Svg>
    </>
  );
}
