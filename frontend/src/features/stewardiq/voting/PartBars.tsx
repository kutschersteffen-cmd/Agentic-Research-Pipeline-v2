import { ChartPlace } from "../../../components/charts/widget/WidgetChart";
import { Box, Label, Legend, Svg, Value, labelWidth, partArea } from "../../../components/charts/widget/marks";
import { textWidth } from "../../../components/charts/widget/text";
import { itemsText } from "./names";

/** Rows of counted items: one bar each, as long as its number, divided into parts. For a single company, whose numbers are small enough
 * to be written on the parts. */

export type PartRow = { key: string; label: string; parts: number[]; /** Stands after the bar. */ end: string };

const ROW = 40;

export function PartBars({ title, parts, rows, values }: { title: string; parts: { name: string; color: number }[]; rows: PartRow[]; values: boolean }) {
  const most = Math.max(1, ...rows.map((r) => r.parts.reduce((a, b) => a + b, 0)));
  return (
    <ChartPlace>
      {(width) => {
        const left = labelWidth(width, rows.map((r) => r.label));
        const plot = width - left - Math.max(...rows.map((r) => textWidth(r.end))) - 14;
        return (
          <>
            <Legend names={parts.map((p) => p.name)} color={(i) => partArea(parts[i].color)} />
            <Svg title={title} width={width} height={rows.length * ROW}>
              {rows.map((row, i) => {
                const y = i * ROW;
                let x = left;
                return (
                  <g key={row.key}>
                    <Label x={left - 12} y={y + ROW / 2} text={row.label} max={left - 14} anchor="end" />
                    {row.parts.map((n, j) => {
                      if (!n) return null;
                      const [from, long] = [x, (n / most) * plot];
                      x += long;
                      return (
                        <g key={parts[j].name}>
                          <Box x={from} y={y + 7} width={Math.max(long - 2, 2)} height={ROW - 14} fill={partArea(parts[j].color)} tip={`${row.label}, ${parts[j].name}\n${itemsText(n)}`} />
                          {values && long > textWidth(`${n}`) + 10 && <text className="wg-on-color" x={from + long / 2 - 1} y={y + ROW / 2 + 5} textAnchor="middle">{n}</text>}
                        </g>
                      );
                    })}
                    <Value x={x + 8} y={y + ROW / 2 + 5}>{row.end}</Value>
                  </g>
                );
              })}
            </Svg>
          </>
        );
      }}
    </ChartPlace>
  );
}
