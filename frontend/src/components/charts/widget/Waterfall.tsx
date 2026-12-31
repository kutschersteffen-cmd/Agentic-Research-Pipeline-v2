import { useState, type ReactNode } from "react";
import { paletteStyle } from "../palettes";
import { axis, bars, csvOf, signed, slug, tableOf, textOf, tipOf, type Bar, type Fall, type Say } from "./fall";
import { Svg, Value } from "./marks";
import { isCut, textWidth, wrapped } from "./text";
import { ShowSwitch, WidgetFrame, type WidgetShow } from "./Widget";
import { ChartPlace } from "./WidgetChart";

const color = (b: Bar) => (b.total ? "var(--c5)" : b.to < b.from ? "var(--c1)" : "var(--c0)");
const MIN_BAR = 2;
const COLUMN = 72;

/** The text on as many lines as it needs; a word that is wider than `max` is broken. */
function lines(text: string, max: number): string[] {
  const out: string[] = [];
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const last = out[out.length - 1];
    if (last !== undefined && textWidth(`${last} ${word}`) <= max) out[out.length - 1] = `${last} ${word}`;
    else if (textWidth(word) <= max) out.push(word);
    else {
      let part = "";
      for (const char of word) {
        if (part && textWidth(part + char) > max) { out.push(part); part = ""; }
        part += char;
      }
      out.push(part);
    }
  }
  return out;
}

type Plan = { list: Bar[]; marks: number[]; cut: boolean; say: Say; title: string };

/** Start, steps and end. Columns where every bar has room for its name, else one row per bar. */
function Waterfall({ fall, say, title }: { fall: Fall; say: Say; title: string }) {
  const list = bars(fall), { marks, cut } = axis(list), plan = { list, marks, cut, say, title };
  return <ChartPlace>{(width) => {
    const left = Math.max(...marks.map((t) => textWidth(signed(t, say)))) + 12, slot = (width - left) / list.length;
    const columns = slot >= COLUMN && list.every((b) => !isCut(b.name, slot - 6));
    return columns ? <Columns {...plan} width={width} left={left} slot={slot} /> : <Rows {...plan} width={width} />;
  }}</ChartPlace>;
}

/** What a bar answers to: the focus, the tip and a name for a screen reader. */
function Mark({ b, say, hit: [x, y, width, height], children }: { b: Bar; say: Say; hit: [x: number, y: number, width: number, height: number]; children: ReactNode }) {
  const tip = tipOf(b, say);
  return (
    <g className="wf-bar" tabIndex={0} role="img" aria-label={tip.replaceAll("\n", ", ")}>
      <rect className="wg-hit" x={x} y={y} width={width} height={height} data-tip={tip} />
      {children}
    </g>
  );
}

function Columns({ list, marks, cut, say, title, width, left, slot }: Plan & { width: number; left: number; slot: number }) {
  const HEIGHT = 330, TOP = 24, PLOT = 246, base = TOP + PLOT, low = marks[0], high = marks[marks.length - 1];
  const y = (v: number) => TOP + PLOT * (1 - (v - low) / (high - low)), zero = cut ? low : 0;
  const bar = Math.min(72, slot * 0.68), x = (i: number) => left + slot * (i + 0.5) - bar / 2;
  return (
    <Svg title={title} width={width} height={HEIGHT}>
      {marks.map((t) => <g key={t}><line className="wg-axis" x1={left} x2={width} y1={y(t)} y2={y(t)} /><text x={left - 10} y={y(t) + 5} textAnchor="end">{signed(t, say)}</text></g>)}
      {list.map((b, i) => {
        const top = y(Math.max(b.total ? zero : b.from, b.to)), end = y(Math.min(b.total ? zero : b.from, b.to));
        const below = !b.total && b.to < b.from && Math.max(end, top + MIN_BAR) + 22 <= base;
        return (
          <Mark key={i} b={b} say={say} hit={[left + slot * i, TOP - 20, slot, HEIGHT - TOP + 20]}>
            {i < list.length - 1 && <line className="wf-join" x1={x(i) + bar} x2={x(i + 1)} y1={y(b.to)} y2={y(b.to)} />}
            <rect x={x(i)} y={top} width={bar} height={Math.max(MIN_BAR, end - top)} rx={2} fill={color(b)} pointerEvents="none" />
            {b.total && cut && <line className="wf-cut" x1={x(i) - 3} x2={x(i) + bar + 3} y1={base - 10} y2={base - 18} />}
            <Value x={x(i) + bar / 2} y={below ? Math.max(end, top + MIN_BAR) + 18 : top - 8} anchor="middle">{textOf(b, say)}</Value>
            {wrapped(b.name, slot - 6, 2).map((line, n) => <text key={n} className={b.total ? "wf-end" : undefined} x={x(i) + bar / 2} y={base + 24 + n * 17} textAnchor="middle">{line}</text>)}
          </Mark>
        );
      })}
    </Svg>
  );
}

function Rows({ list, marks, cut, say, title, width }: Plan & { width: number }) {
  const low = marks[0], high = marks[marks.length - 1], zero = cut ? low : 0, BAR = 22;
  const name = Math.min(width * 0.4, 150, Math.max(...list.map((b) => textWidth(b.name))) + 12), room = Math.max(...list.map((b) => textWidth(textOf(b, say)))) + 10;
  const x = (v: number) => name + ((v - low) / (high - low)) * (width - name - room);
  const names = list.map((b) => lines(b.name, name - 12)), heights = names.map((n) => Math.max(40, n.length * 17 + 14));
  const tops = heights.map((_, i) => heights.slice(0, i).reduce((sum, h) => sum + h, 0)), bar = (i: number) => tops[i] + (heights[i] - BAR) / 2;
  return (
    <Svg title={title} width={width} height={tops[tops.length - 1] + heights[heights.length - 1]}>
      {list.map((b, i) => {
        const a = x(Math.min(b.total ? zero : b.from, b.to)), z = x(Math.max(b.total ? zero : b.from, b.to));
        return (
          <Mark key={i} b={b} say={say} hit={[0, tops[i], width, heights[i]]}>
            {names[i].map((line, n) => <text key={n} className={b.total ? "wf-end" : undefined} x={0} y={tops[i] + heights[i] / 2 + (n - (names[i].length - 1) / 2) * 17 + 5}>{line}</text>)}
            <rect x={a} y={bar(i)} width={Math.max(MIN_BAR, z - a)} height={BAR} rx={2} fill={color(b)} pointerEvents="none" />
            {b.total && cut && <line className="wf-cut" x1={name + 9} x2={name + 15} y1={bar(i) + BAR} y2={bar(i)} />}
            <Value x={Math.max(a, z) + 7} y={bar(i) + 16}>{textOf(b, say)}</Value>
            {i < list.length - 1 && <line className="wf-join" x1={x(b.to)} x2={x(b.to)} y1={bar(i) + BAR} y2={bar(i + 1)} />}
          </Mark>
        );
      })}
    </Svg>
  );
}

function downloadCsv(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8;" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** The waterfall in its widget frame: chart or table, and Export as a CSV file. */
export function WaterfallWidget({ title, subtitle, fall, say, note }: { title: string; subtitle?: string; fall: Fall; say: Say; note?: string }) {
  const [show, setShow] = useState<WidgetShow>("chart");
  const list = bars(fall), { marks, cut } = axis(list);
  const notes = [show === "chart" && cut && `The axis starts at ${signed(marks[0], say)}, not at zero.`, note].filter(Boolean).join(" ");
  const controls = (
    <>
      <ShowSwitch show={show} onShow={setShow} />
      <span className="wg-group"><button type="button" className="wg-button" onClick={() => downloadCsv(csvOf(list), `${slug(title)}.csv`)}>Export</button></span>
    </>
  );
  return (
    <div style={paletteStyle("App")}>
      <WidgetFrame title={title} subtitle={subtitle} note={notes || undefined} controls={controls}>
        {show === "chart" ? <Waterfall fall={fall} say={say} title={title} /> : (
          <div className="tb-table-wrap">
            <table className="tb-table" aria-label={title}>
              <thead><tr><th>Step</th><th className="tb-number">Change</th><th className="tb-number">Level</th></tr></thead>
              <tbody>{tableOf(list, say).map(([name, change, level], i) => <tr key={i}><td>{name}</td><td className="tb-number">{change}</td><td className="tb-number">{level}</td></tr>)}</tbody>
            </table>
          </div>
        )}
      </WidgetFrame>
    </div>
  );
}
