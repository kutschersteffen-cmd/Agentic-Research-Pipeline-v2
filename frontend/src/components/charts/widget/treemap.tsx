import { sum, type Figure, type FigureRow } from "./figure";
import { RowMarks, Svg, seriesColor, tipOf, type Drawing } from "./marks";
import { cut, percent, textWidth, twoLines } from "./text";

/** The treemap: the area of a box is the value of its row. */

export type Place = { x: number; y: number; width: number; height: number };

/** Places for the values, largest first, that fill the area with boxes as square as possible (squarified treemap). */
export function squarify(values: number[], width: number, height: number): Place[] {
  const scale = (width * height) / (sum(values) || 1);
  const places: Place[] = [];
  const free = { x: 0, y: 0, width, height };
  while (places.length < values.length) {
    const side = Math.min(free.width, free.height);
    const rest = values.slice(places.length).map((v) => v * scale);
    let taken = 1;
    while (taken < rest.length && longest(rest.slice(0, taken + 1), side) <= longest(rest.slice(0, taken), side)) taken += 1;
    const strip = rest.slice(0, taken);
    const depth = sum(strip) / side;
    const upright = free.width >= free.height;
    let along = 0;
    for (const area of strip) {
      const length = area / depth;
      places.push(upright ? { x: free.x, y: free.y + along, width: depth, height: length } : { x: free.x + along, y: free.y, width: length, height: depth });
      along += length;
    }
    if (upright) { free.x += depth; free.width -= depth; } else { free.y += depth; free.height -= depth; }
  }
  return places;
}

/** The worst ratio of long to short side when the areas share one strip along `side`. */
function longest(areas: number[], side: number): number {
  const total = sum(areas);
  return Math.max(...areas.map((a) => { const ratio = (a * side * side) / (total * total); return Math.max(ratio, 1 / ratio); }));
}

const MOST = 24;

/** The boxes of one series: the largest are the strongest, and a name is written only where it fits. */
function Boxes({ figure, j, rows, place }: { figure: Figure; j: number; rows: FigureRow[]; place: Place }) {
  const boxes = squarify(rows.map((r) => r.values[j] ?? 0), place.width, place.height);
  return rows.map((row, i) => {
    const { width, height } = boxes[i];
    const [x, y] = [place.x + boxes[i].x, place.y + boxes[i].y];
    const name = twoLines(row.label, width - 18);
    const value = figure.format(row.values[j] ?? 0);
    const nameFits = height > 14 + name.length * 17 && width > 34 && !name.some((line) => line.endsWith("…"));
    const valueFits = nameFits && height > 34 + name.length * 17 && textWidth(value) < width - 14;
    const color = `var(--d${figure.series[j].color})`;
    return (
      <RowMarks figure={figure} key={row.key} row={row} area={[x, y, width, height]}>
        <rect x={x + 1} y={y + 1} width={Math.max(width - 2, 0)} height={Math.max(height - 2, 0)} rx={2} data-tip={tipOf(figure, row, j)}
          style={{ fill: `color-mix(in oklab, ${color} ${Math.max(100 - i * 4, 30)}%, #101826)` }} />
        {nameFits && name.map((line, n) => <text key={n} className="wg-on-color" x={x + 10} y={y + 21 + n * 17}>{line}</text>)}
        {valueFits && <text className="wg-on-color" x={x + 10} y={y + 21 + name.length * 17}>{value}</text>}
      </RowMarks>
    );
  });
}

/** One treemap, or one per series side by side (below each other on a narrow page). */
export function Treemap({ figure, width }: Drawing) {
  const { series, title } = figure;
  const many = series.length > 1;
  const stacked = width < 560;
  const each = { width: many && !stacked ? (width - 20) / 2 : width, height: many ? 300 : 340 };
  const wholes = series.map((s, j) => {
    const all = figure.rows.filter((r) => (r.values[j] ?? 0) > 0).sort((a, b) => (b.values[j] ?? 0) - (a.values[j] ?? 0));
    const rows = all.slice(0, MOST);
    const shown = percent(sum(rows.map((r) => r.values[j])), sum(all.map((r) => r.values[j])));
    const note = all.length > MOST ? `${many ? `${s.name} ` : ""}the ${MOST} largest of ${all.length.toLocaleString("en-US")}, ${shown} of the total` : "";
    return { rows, note, x: many && !stacked ? j * (each.width + 20) : 0, y: many && stacked ? j * 340 : 0 };
  });
  const notes = wholes.map((w) => w.note).filter(Boolean);
  return (
    <>
      <Svg title={title} width={width} height={!many ? each.height : stacked ? 664 : 324}>
        {wholes.map(({ rows, x, y }, j) => (
          <g key={j}>
            {many && <rect x={x} y={y + 1} width={11} height={11} rx={2} fill={seriesColor(figure, j)} />}
            {many && <text x={x + 17} y={y + 12}>{cut(series[j].name, each.width - 20)}</text>}
            <Boxes figure={figure} j={j} rows={rows} place={{ ...each, x, y: many ? y + 24 : 0 }} />
          </g>
        ))}
      </Svg>
      {notes.length > 0 && <p className="wg-note">{`Shown: ${notes.join("; ")}.`}</p>}
    </>
  );
}
