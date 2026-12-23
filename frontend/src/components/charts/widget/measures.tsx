import type { FigureRow } from "./figure";
import { Box, Label, RowMarks, Svg, Value, labelWidth, present, seriesColor, type Drawing } from "./marks";
import { isCut, textWidth, twoLines } from "./text";

const GAP = 22;
const ROW = 34;
const SHORTEST = 24; // the least room for the longest bar

/** Several measures of the same rows beside each other, each with a column and a scale of its own; on a phone in blocks below each other.
 * The numbers are always written: bars of different scales cannot be compared by eye. */
export function SideBySide({ figure, width }: Omit<Drawing, "values">) {
  const { rows, series, title } = figure;
  const left = labelWidth(width, rows.map((r) => r.label));
  const measures = series.map((s, j) => {
    const text = (row: FigureRow) => { const v = row.values[j]; return v === null ? "–" : (s.format ?? figure.format)(v); };
    return { j, name: s.name, text, max: Math.max(...present(rows.map((r) => r.values[j])), 1e-9), room: Math.max(...rows.map((r) => textWidth(text(r)))) + 10 };
  });
  const columnOf = (perBlock: number) => (width - left - GAP * (perBlock - 1)) / perBlock;
  const fits = (perBlock: number) => measures.every((m) => m.room + SHORTEST <= columnOf(perBlock) && !isCut(m.name, columnOf(perBlock)));
  let perBlock = measures.length;
  while (perBlock > 1 && !fits(perBlock)) perBlock -= 1;
  const column = columnOf(perBlock);
  const head = measures.some((m) => twoLines(m.name, column).length > 1) ? 44 : 28;
  const block = head + rows.length * ROW;
  const blocks = Math.ceil(measures.length / perBlock);
  const placed = measures.map((m) => ({ ...m, x: left + (m.j % perBlock) * (column + GAP), y: Math.floor(m.j / perBlock) * (block + 16) }));
  return (
    <Svg title={title} width={width} height={blocks * (block + 16) - 16}>
      {placed.map((m) => <Label key={m.j} x={m.x} y={m.y + head / 2 - 4} text={m.name} max={column} />)}
      {rows.map((row, i) => (
        <RowMarks figure={figure} key={row.key} row={row} area={[0, head + i * ROW, width, ROW]}>
          {Array.from({ length: blocks }, (_, b) => <Label key={b} x={left - 12} y={b * (block + 16) + head + (i + 0.5) * ROW} text={row.label} max={left - 14} anchor="end" />)}
          {placed.map((m) => {
            const v = row.values[m.j];
            const y = m.y + head + i * ROW;
            const length = v === null ? 0 : Math.max(2, (v / m.max) * (column - m.room));
            return (
              <g key={m.j}>
                <Box x={m.x} y={y + 6} width={length} height={ROW - 12} fill={seriesColor(figure, m.j)} tip={`${row.label}\n${m.name}: ${m.text(row)}`} />
                <Value x={m.x + length + 7} y={y + ROW / 2 + 5}>{m.text(row)}</Value>
              </g>
            );
          })}
        </RowMarks>
      ))}
    </Svg>
  );
}
