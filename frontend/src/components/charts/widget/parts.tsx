import { sum, turned, withOther, type FigureRow } from "./figure";
import { Box, Label, Legend, RowMarks, Svg, Value, labelWidth, partArea, partColor, seriesColor, type Drawing } from "./marks";
import { cut, percent, textWidth, twoLines } from "./text";
import { GAP } from "../../../lib/gap";

/** Charts of parts of a whole: donut, waffle and 100 % stacked. The treemap has its own module. */

type Share = { key: string; label: string; value: number; tip: string; color: string; /** For the pointer only: the row in the list beside it is the button. */ onOpen?: () => void };

const rowColor = (row: FigureRow, i: number) => partColor(row.color ?? i);

/** The parts of one whole as slices of a ring, clockwise from the top. */
function Ring({ shares, radius, total }: { shares: Share[]; radius: number; total: string }) {
  const whole = sum(shares.map((s) => s.value)) || 1;
  const thickness = radius * 0.35;
  const middle = radius - thickness / 2;
  const around = 2 * Math.PI * middle;
  const gap = shares.filter((s) => s.value > 0).length > 1 ? 2 : 0;
  let start = 0;
  return (
    <>
      {shares.map((s) => {
        const length = (s.value / whole) * around;
        const offset = -start;
        start += length;
        return s.value > 0 && (
          <circle key={s.key} cx={radius} cy={radius} r={middle} fill="none" stroke={s.color} strokeWidth={thickness} data-tip={s.tip} onClick={s.onOpen}
            strokeDasharray={`${Math.max(length - gap, 0.5)} ${around}`} strokeDashoffset={offset} transform={`rotate(-90 ${radius} ${radius})`} />
        );
      })}
      <Label x={radius} y={radius} text={total} max={radius * 1.2} anchor="middle" />
    </>
  );
}

/** How many of 100 squares each part gets: rounded down, then the largest remainders fill up to 100. */
export function squares(parts: number[]): number[] {
  const whole = sum(parts) || 1;
  const exact = parts.map((v) => (100 * v) / whole);
  const counts = exact.map(Math.floor);
  const byRemainder = [...parts.keys()].sort((a, b) => (exact[b] % 1) - (exact[a] % 1));
  for (const i of byRemainder.slice(0, 100 - sum(counts))) counts[i] += 1;
  return counts;
}

function Squares({ shares, radius }: { shares: Share[]; radius: number }) {
  const step = (radius * 2) / 9.7;
  const counts = squares(shares.map((s) => s.value));
  const cells = counts.flatMap((count, part) => Array.from({ length: count }, () => part));
  return cells.map((part, i) => (
    <Box key={i} x={(i % 10) * step} y={Math.floor(i / 10) * step} width={step - 3} height={step - 3} fill={shares[part].color} tip={`${shares[part].label}\n${counts[part]} of 100`} onClick={shares[part].onOpen} />
  ));
}

/** A donut or a waffle for each series, and one list that names the parts with their shares. */
export function Wholes({ figure, width, as }: Drawing & { as: "donut" | "waffle" }) {
  const { series, format, title, share } = figure;
  const many = series.length > 1;
  const rows = withOther(figure.ordered ? figure.rows : [...figure.rows].sort((a, b) => sum(b.values) - sum(a.values)));
  const totals = series.map((_, j) => sum(rows.map((r) => r.values[j])));
  const radius = many ? 74 : 92;
  const top = many ? 24 : 0;
  const step = 2 * radius + 22;
  const drawn = series.length * step - 22;
  const tip = (r: FigureRow, j: number) => {
    const value = r.values[j] ?? 0;
    return `${r.label}${many ? `, ${series[j].name}` : ""}\n${format(value)}${share ? "" : `${GAP}${percent(value, totals[j])}`}`;
  };
  const pictures = series.map((s, j) => {
    const shares = rows.map((r, i) => ({ key: r.key, label: r.label, value: r.values[j] ?? 0, tip: tip(r, j), color: rowColor(r, i), onOpen: r.onOpen }));
    return (
      <g key={j}>
        {many && <Box x={j * step} y={1} width={11} height={11} fill={seriesColor(figure, j)} tip={s.name} />}
        {many && <text x={j * step + 17} y={12}>{cut(s.name, 2 * radius - 20)}</text>}
        <g transform={`translate(${j * step} ${top})`} data-opens={rows.some((r) => r.onOpen) || undefined}>
          {as === "donut" ? <Ring shares={shares} radius={radius} total={share ? "" : format(totals[j])} /> : <Squares shares={shares} radius={radius} />}
        </g>
      </g>
    );
  });
  const shareOf = (r: FigureRow, j: number) => percent(r.values[j] ?? 0, totals[j]);
  const parts = rows.filter((r) => (r.values[0] ?? 0) >= totals[0] * 0.0005); // what reads as 0.0 % draws no part
  if (as === "donut" && !many && parts.length === 1) {
    // One part is the whole: a full ring says nothing that its name and number do not.
    return (
      <Svg title={title} width={width} height={64}>
        <RowMarks figure={figure} row={parts[0]} area={[0, 0, width, 64]}>
          <text className="wg-only" x={0} y={26} data-tip={tip(parts[0], 0)}>{shareOf(parts[0], 0)}</text>
          <Label x={0} y={48} text={`${parts[0].label}${share ? "" : `${GAP}${format(totals[0])}`}`} max={width} />
        </RowMarks>
      </Svg>
    );
  }
  const height = 2 * radius + top + 4;
  const listLeft = drawn + 30;
  if (width < listLeft + (many ? 280 : 190)) {
    return (
      <>
        <Svg title={title} width={Math.min(width, drawn)} height={height}>{pictures}</Svg>
        <Legend names={rows.map((r) => `${r.label} ${series.map((_, j) => shareOf(r, j)).join(" | ")}`)} color={(i) => rowColor(rows[i], i)} onOpen={(i) => rows[i].onOpen} />
      </>
    );
  }
  const column = many ? 64 : 68;
  const room = width - listLeft - 26 - series.length * column;
  const line = rows.some((r) => twoLines(r.label, room).length > 1) ? 38 : 30;
  const columnEnd = (j: number) => width - (series.length - 1 - j) * column;
  return (
    <Svg title={title} width={width} height={Math.max(height, rows.length * line + (many ? 24 : 6))}>
      {pictures}
      {many && series.map((s, j) => <Box key={j} x={columnEnd(j) - 11} y={1} width={11} height={11} fill={seriesColor(figure, j)} tip={s.name} />)}
      {rows.map((r, i) => {
        const y = (many ? 36 : 16) + i * line;
        return (
          <RowMarks figure={figure} key={r.key} row={r} area={[listLeft - 6, y - line / 2, width - listLeft + 6, line]}>
            <Box x={listLeft} y={y - 6} width={12} height={12} fill={rowColor(r, i)} tip={r.label} />
            <Label x={listLeft + 22} y={y} text={r.label} max={room} />
            {series.map((_, j) => <Value key={j} x={columnEnd(j)} y={y + 5} anchor="end">{shareOf(r, j)}</Value>)}
          </RowMarks>
        );
      })}
    </Svg>
  );
}

/** One full-width bar per row, cut by the series; when portfolios are compared, one bar per portfolio, cut by the rows. */
export function Stacked({ figure, width, values }: Drawing) {
  const { rows, series } = figure.compared ? turned({ ...figure, rows: withOther(figure.rows) }) : { ...figure, rows: figure.rows.slice(0, 15) };
  const rowHeight = figure.compared ? 52 : 34;
  const left = labelWidth(width, rows.map((r) => r.label));
  return (
    <>
      <Legend names={series.map((s) => s.name)} color={(j) => partArea(series[j].color)} />
      <Svg title={figure.title} width={width} height={rows.length * rowHeight}>
        {rows.map((row, i) => {
          const whole = sum(row.values) || 1;
          let end = left;
          return (
            <RowMarks figure={figure} key={row.key} row={row} area={[0, i * rowHeight, width, rowHeight]}>
              <Label x={left - 12} y={(i + 0.5) * rowHeight} text={row.label} max={left - 14} anchor="end" />
              {row.values.map((v, j) => {
                if (!v) return null;
                const length = (v / whole) * (width - left);
                const x = end;
                end += length;
                const share = `${Math.round((100 * v) / whole)}%`;
                return (
                  <g key={j}>
                    <Box x={x} y={i * rowHeight + 5} width={length - 2} height={rowHeight - 10} fill={partArea(series[j].color)} tip={`${row.label}, ${series[j].name}\n${figure.format(v)}, ${percent(v, whole)}`} />
                    {values && length > textWidth(share) + 14 && <text className="wg-on-color" x={x + length / 2} y={(i + 0.5) * rowHeight + 5} textAnchor="middle">{share}</text>}
                  </g>
                );
              })}
            </RowMarks>
          );
        })}
      </Svg>
    </>
  );
}
