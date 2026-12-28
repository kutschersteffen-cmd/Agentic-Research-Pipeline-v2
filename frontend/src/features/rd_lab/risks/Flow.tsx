import { useState } from "react";
import { LINES, inSector, number, percent, type Risks } from "./model";
import { Bar, Drawing, button, riskHref, tip } from "./parts";

const W = 1040, H = 574, NODE = 8, LEFT = 236, RIGHT = W - 236, GAP = 16, TOP = 20;

/** From the area of a risk to the line of the model it acts on. The width of a band is how often its risks are named. */
export function Flow({ risks, sector }: { risks: Risks; sector: string }) {
  const [picked, setPicked] = useState<[number, number] | null>(null);
  const n = risks.categories.map((_, i) => inSector(risks, i, sector));
  const inBand = (area: number, line: number) => risks.categories.flatMap((c, i) => (c.area === risks.areas[area] && c.line === LINES[line][0] ? [i] : []));
  const table = risks.areas.map((_, a) => LINES.map((_line, l) => inBand(a, l).reduce((sum, i) => sum + n[i], 0)));
  const total = table.flat().reduce((a, b) => a + b, 0);
  if (!total) return <p className="muted">Nothing is named here.</p>;
  const scale = (H - 44 - 6 * GAP) / total;
  const place = (sums: number[]) => { let y = TOP; return sums.map((s) => { const at = y; y += s * scale + GAP; return at; }); };
  const areaSums = table.map((row) => row.reduce((a, b) => a + b, 0)), lineSums = LINES.map((_, l) => table.reduce((sum, row) => sum + row[l], 0));
  const areaAt = place(areaSums), lineAt = place(lineSums), fromNext = [...areaAt], toNext = [...lineAt];
  const bands = table.flatMap((row, a) => row.map((value, l) => ({ a, l, value })));
  const largest = bands.reduce((x, y) => (y.value > x.value ? y : x));
  const [area, line] = picked && table[picked[0]][picked[1]] ? picked : [largest.a, largest.l];
  const inside = inBand(area, line).sort((a, b) => n[b] - n[a]);
  const middle = (LEFT + RIGHT) / 2;
  const node = (y: number, sum: number, x: number, name: string, end: boolean) => sum > 0 && (
    <g key={name}>
      <rect className="cr-node" x={x} y={y} width={NODE} height={Math.max(2, sum * scale)} rx="2" />
      <text className="cr-name" x={end ? x + 18 : x - 10} y={y + sum * scale / 2 + 1} textAnchor={end ? "start" : "end"}>{name}</text>
      <text className="cr-small" x={end ? x + 18 : x - 10} y={y + sum * scale / 2 + 16} textAnchor={end ? "start" : "end"}>{percent(sum / total)}</text>
    </g>
  );
  return (
    <>
      <Drawing width={W} height={H} min={760} label="Flow from areas to the lines of the model">
        {bands.map(({ a, l, value }) => {
          if (!value) return null;
          const h = value * scale, y = fromNext[a], to = toNext[l];
          fromNext[a] += h; toNext[l] += h;
          return <path key={`${a}-${l}`} className={a === area && l === line ? "cr-band on" : "cr-band"} {...button(`${risks.areas[a]} to ${LINES[l][1]}, ${value} namings`, () => setPicked([a, l]), a === area && l === line)}
            {...tip(`${number(value)} namings`, risks.areas[a], LINES[l][1])} d={`M${LEFT + NODE} ${y}C${middle} ${y} ${middle} ${to} ${RIGHT - NODE} ${to}V${to + h}C${middle} ${to + h} ${middle} ${y + h} ${LEFT + NODE} ${y + h}Z`} />;
        })}
        {risks.areas.map((name, a) => node(areaAt[a], areaSums[a], LEFT, name, false))}
        {LINES.map(([, name], l) => node(lineAt[l], lineSums[l], RIGHT - NODE, name, true))}
      </Drawing>
      <p className="muted">How often the risks of an area are named, and which line of the model they act on. A company counts once for each risk it names. Click a band.</p>
      <section className="cr-inside">
        <h3>{risks.areas[area]} → {LINES[line][1]}</h3>
        {inside.map((i) => <a key={i} className="cr-row" href={riskHref(risks.categories[i].key)}><span>{risks.categories[i].name}</span><Bar share={n[i] / Math.max(1, n[inside[0]])} /><span className="tb-number">{n[i]}</span></a>)}
      </section>
    </>
  );
}
