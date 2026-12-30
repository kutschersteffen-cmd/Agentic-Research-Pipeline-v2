import { Svg, Value } from "../../../../components/charts/widget/marks";
import { cut, textWidth } from "../../../../components/charts/widget/text";
import { dayMonth } from "../../../../lib/issuer360";
import { bandsOf, coveredFrom, percent, type Band, type Figures } from "./content";

/** Covered financed emissions of one year: each company adds its share as a band from the day of its first answer. The axis is
 * all financed emissions, so it ends at 100 %; the dashes are the target path. */

const HEIGHT = 288;
const [TOP, BASE, LEFT, RIGHT] = [16, HEIGHT - 34, 52, 56];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MOST_NAMES = 6;
const FIRST_NAME = TOP + 12;
const NAME_ROW = 20;
const NAMED_FROM = 1; // percent; a thinner band is only told apart by its tip
const y = (pct: number) => TOP + (BASE - TOP) * (1 - pct / 100);

export function EmissionsBands({ emissions, target, year, width, values, title, onOpen }: {
  emissions: NonNullable<Figures["emissions"]>; target: number[] | null; year: number; width: number; values: boolean; title: string; onOpen?: (band: Band) => void;
}) {
  const plot = width - LEFT - RIGHT;
  const month = plot / 12;
  const at = (day: string) => LEFT + (plot * (Date.parse(day) - Date.UTC(year, 0, 1))) / (Date.UTC(year + 1, 0, 1) - Date.UTC(year, 0, 1));
  const last = emissions.points.at(-1);
  const bands = last ? bandsOf(emissions) : [];
  const from = coveredFrom(emissions); // nothing is drawn before the first holdings
  const startOf = (b: Band) => at(from && from > b.since ? from : b.since);
  /** How high the bands stand left of `x`. */
  const heightAt = (x: number) => bands.findLast((b) => startOf(b) < x)?.to ?? 0;
  const end = last ? at(last.date) + plot / 365 : LEFT; // the end of the last day
  const total = bands.at(-1)?.to ?? 0;
  const above = y(Math.max(total, target?.[3] ?? 0)); // names stand above everything that is drawn
  const rows = Math.min(MOST_NAMES, Math.floor((above - FIRST_NAME - 26) / NAME_ROW) + 1);
  const named = width > 420 && values ? bands.filter((b) => b.to - b.from >= NAMED_FROM).sort((a, b) => b.to - b.from - (a.to - a.from)).slice(0, Math.max(rows, 0)).sort((a, b) => a.since.localeCompare(b.since)) : [];
  return (
    <Svg title={title} width={width} height={HEIGHT}>
      {[0, 25, 50, 75, 100].map((t) => (
        <g key={t}>
          <line className="wg-axis" x1={LEFT} x2={width - RIGHT} y1={y(t)} y2={y(t)} />
          <text x={LEFT - 10} y={y(t) + 5} textAnchor="end">{`${t} %`}</text>
        </g>
      ))}
      {MONTHS.map((label, i) => i % (month < 34 ? 2 : 1) === 0 && <text key={label} x={LEFT + month * (i + 0.5)} y={HEIGHT - 10} textAnchor="middle">{label}</text>)}
      {bands.map((b) => {
        const [x, top, thick] = [startOf(b), y(b.to), y(b.from) - y(b.to)];
        const share = percent(b.to - b.from);
        const open = onOpen && (() => onOpen(b));
        return (
          <g key={b.company.company_uuid} role={open && "button"} tabIndex={open && 0} aria-label={`${b.company.name}, ${share}`} onClick={open}
            onKeyDown={(e) => { if (open && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); open(); } }}>
            <rect x={x} y={top} width={Math.max(end - x, 2)} height={Math.max(thick - 1, 0.6)} fill="var(--c2)"
              data-tip={`${b.company.name}\n+${share} since ${dayMonth(b.since)}\nTogether ${percent(b.to)}`} />
          </g>
        );
      })}
      {named.map((b, i) => <BandName key={b.company.company_uuid} band={b} x={startOf(b)} base={above - 26 - (named.length - 1 - i) * NAME_ROW} width={width} />)}
      {target && <TargetPath target={target} x={(quarter) => LEFT + (plot * quarter) / 4} narrow={width < 420} heightAt={heightAt} />}
      {last && <Value x={end + 6} y={y(total) + (target && Math.abs(target[3] - total) < 7 && end > width - RIGHT - 30 ? 18 : 5)}>{percent(total)}</Value>}
    </Svg>
  );
}

/** The name of a band above everything else, with a line down to where the band starts. */
function BandName({ band, x, base, width }: { band: Band; x: number; base: number; width: number }) {
  const share = `+${percent(band.to - band.from)}`;
  const text = `${share} ${cut(band.company.name, 180)}`;
  const left = x + textWidth(text) + 8 > width;
  return (
    <>
      <line className="wg-axis" x1={x} x2={x} y1={base - 10} y2={y(band.to)} />
      <text className="wg-name" aria-label={`${share} ${band.company.name}`} x={left ? x - 6 : x + 6} y={base} textAnchor={left ? "end" : "start"}>{text}</text>
    </>
  );
}

/** Level through the first quarter, then straight from quarter end to quarter end. */
function TargetPath({ target, x, narrow, heightAt }: { target: number[]; x: (quarter: number) => number; narrow: boolean; heightAt: (x: number) => number }) {
  const first = `Target ${percent(target[0])}`;
  /** A number stands above the path, and above the bands where they are higher. */
  const above = (pct: number, right: number) => y(Math.max(pct, heightAt(right))) - 9;
  const ends = target.map((pct, i) => ({ x: x(i + 1), y: y(pct), pct }));
  return (
    <>
      <path d={`M${x(0)},${y(target[0])}${ends.map((e) => `L${e.x},${e.y}`).join("")}`} fill="none" stroke="var(--arp-ink)" strokeWidth={2} strokeDasharray="6 5" />
      {ends.map((e, i) => <circle key={i} cx={e.x} cy={e.y} r={4} fill="var(--arp-ground)" stroke="var(--arp-ink)" strokeWidth={2} data-tip={`Target, end of ${MONTHS[i * 3 + 2]}\n${percent(e.pct)}`} />)}
      <text className="wg-name" x={x(0) + 6} y={above(target[0], x(0) + 6 + textWidth(first))}>{first}</text>
      {!narrow && [1, 2].map((i) => <text key={i} className="wg-name" x={ends[i].x - 8} y={above(target[i], ends[i].x)} textAnchor="end">{percent(target[i])}</text>)}
      <text className="wg-name" x={ends[3].x + 8} y={ends[3].y + 5}>{percent(target[3])}</text>
    </>
  );
}
