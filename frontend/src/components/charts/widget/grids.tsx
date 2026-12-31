import { Box, Label, RowMarks, SeriesLegend, Svg, Value, labelWidth, largest, present, seriesColor, tipOf, type Drawing } from "./marks";
import { cut, isCut, textWidth, twoLines } from "./text";

/** Charts with one field per row and series: heat map and small multiples. */

export function Heatmap({ figure, width }: Drawing) {
  const { series, format, title, compared, overTime, additive } = figure;
  const rows = overTime ? figure.rows : figure.rows.slice(0, 15);
  const rowHeight = 36;
  const left = labelWidth(width, rows.map((r) => r.label));
  const column = (width - left) / series.length;
  const max = Math.max(...rows.flatMap((r) => present(r.values)), 1e-9);
  /** Names that fit no narrow column stand upright. */
  const upright = series.some((s) => isCut(s.name, column - 6));
  const top = upright ? Math.max(...series.map((s) => textWidth(s.name))) + 12 : series.some((s) => twoLines(s.name, column - 6).length > 1) ? 44 : 28;
  const color = (j: number) => `var(--d${compared && series.length === 2 ? series[j].color : 0})`;
  const narrow = rows.some((r) => present(r.values).some((v) => textWidth(format(v)) >= column - 4));
  /** Without the unit in every field when one is too narrow for it. */
  const written = (v: number) => (narrow ? format(v).replace(/[^\d.,−<>-]/g, "") : format(v));
  return (
    <Svg title={title} width={width} height={top + rows.length * rowHeight}>
      {series.map((s, j) => {
        const x = left + column * (j + 0.5);
        return upright
          ? <text key={j} transform={`translate(${x + 5} ${top - 6}) rotate(-90)`}>{s.name}</text>
          : <Label key={j} x={x} y={top / 2 - 4} text={s.name} max={column - 6} anchor="middle" />;
      })}
      {rows.map((row, i) => {
        const y = top + i * rowHeight;
        return (
          <RowMarks figure={figure} key={row.key} row={row} area={[0, y, width, rowHeight]}>
            <Label x={left - 12} y={y + rowHeight / 2} text={row.label} max={left - 14} anchor="end" />
            {row.values.map((v, j) => {
              const x = left + column * j;
              if (v === null || (additive && !v)) return <text key={j} x={x + column / 2} y={y + rowHeight / 2 + 5} textAnchor="middle">–</text>;
              const strength = 0.1 + (0.6 * v) / max; // at most 0.7: above that the numbers are hard to read on some palettes
              return (
                <g key={j}>
                  <Box x={x + 1} y={y + 1} width={column - 2} height={rowHeight - 2} fill={color(j)} opacity={strength} tip={tipOf(figure, row, j)} />
                  <text className="wg-value" x={x + column / 2} y={y + rowHeight / 2 + 5} textAnchor="middle">{written(v)}</text>
                </g>
              );
            })}
          </RowMarks>
        );
      })}
    </Svg>
  );
}

const PLOT = 62; // the height of the largest column
const BASE = 111;

/** One small column chart per row, all on the same scale. */
export function SmallMultiples({ figure, width, values }: Drawing) {
  const { series, format, title, overTime } = figure;
  const perLine = width > 700 ? 4 : width > 420 ? 3 : 2;
  const cell = (width - (perLine - 1) * 20) / perLine;
  const height = overTime ? 134 : 116;
  const rows = figure.rows.slice(0, overTime ? 12 : 8);
  const max = largest(figure);
  const step = Math.min(cell / series.length, 56);
  const last = series.length - 1;
  const color = (j: number) => (overTime ? "var(--c0)" : seriesColor(figure, j));
  const valueShown = (j: number, text: string) => values && (overTime ? j === last : step > textWidth(text) + 4);
  return (
    <>
      {!overTime && <SeriesLegend figure={figure} />}
      <Svg title={title} width={width} height={Math.ceil(rows.length / perLine) * (height + 16)}>
        {rows.map((row, i) => {
          const x = (i % perLine) * (cell + 20);
          const y = Math.floor(i / perLine) * (height + 16);
          return (
            <RowMarks figure={figure} key={row.key} row={row} area={[x, y, cell, height]}>
              <text x={x} y={y + 14}>{cut(row.label, cell)}</text>
              <line className="wg-axis" x1={x} x2={x + cell} y1={y + BASE + 1} y2={y + BASE + 1} />
              {row.values.map((v, j) => {
                if (v === null) return null;
                const column = (v / max) * PLOT;
                const top = overTime ? (Math.max(...present(row.values)) / max) * PLOT : column; // the one value over time stands above its neighbours
                return (
                  <g key={j}>
                    <Box x={x + step * j + 3} y={y + BASE - column} width={step - 6} height={column} fill={color(j)} tip={tipOf(figure, row, j)} />
                    {valueShown(j, format(v)) && <Value x={overTime ? x + step * series.length - 3 : x + step * (j + 0.5)} y={y + BASE - 6 - top} anchor={overTime ? "end" : "middle"}>{format(v)}</Value>}
                  </g>
                );
              })}
              {overTime && <text x={x + 3} y={y + 130}>{series[0].name}</text>}
              {overTime && last > 0 && <text x={x + step * series.length - 3} y={y + 130} textAnchor="end">{series[last].name}</text>}
            </RowMarks>
          );
        })}
      </Svg>
      {figure.rows.length > rows.length && <p className="wg-note">{`Shown: the ${rows.length} largest of ${figure.rows.length.toLocaleString("en-US")}.`}</p>}
    </>
  );
}
