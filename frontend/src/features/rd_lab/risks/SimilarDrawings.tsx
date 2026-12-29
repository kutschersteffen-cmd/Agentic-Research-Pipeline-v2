import type { Similarity } from "./api";
import { leavesUnder, pair, type Group, type Risks } from "./model";
import { Drawing, button, tip } from "./parts";
import { titleLines, type Drawn, type Link, type Spot } from "./similarLayout";

export type Chosen = { risks: Risks; picked: number; onPick: (category: number) => void; lit: (category: number) => boolean };
type Grouped = Chosen & { similarity: Similarity; groups: Group[] };

const classes = (...names: (string | false)[]) => names.filter(Boolean).join(" ");
const asRisk = ({ risks, picked, onPick }: Chosen, i: number) => {
  const { name, area } = risks.categories[i], companies = `${risks.named[i].length} companies`;
  return { ...button(`${name}, ${companies}`, () => onPick(i), i === picked), ...tip(companies, name, area) };
};

/** Risks in their groups, with lines between them. `hub`: every risk hangs on the title of its group instead. */
export function GroupsDrawing({ drawn, groups, hub = false, label, ...chosen }: Chosen & { drawn: Drawn; groups: Group[]; hub?: boolean; label: string }) {
  const { picked, lit } = chosen, { spots, frames, links, w, h } = drawn;
  const least = Math.min(...links.map((l) => l.value)), most = Math.max(...links.map((l) => l.value));
  const mine = (l: Link) => l.a === picked || l.b === picked;
  const near = new Set(links.filter(mine).map((l) => (l.a === picked ? l.b : l.a)));
  const line = (l: Link) => <line key={`${l.a}-${l.b}`} className={mine(l) ? "cr-link on" : "cr-link"} x1={spots[l.a].x} y1={spots[l.a].y} x2={spots[l.b].x} y2={spots[l.b].y} strokeWidth={1 + ((l.value - least) / Math.max(1, most - least)) * 4} />;
  return (
    <Drawing width={w + 4} height={h + 4} min={w * 0.85} label={label}>
      <g transform="translate(2 2)">
        {frames.map((f) => <rect key={f.name} className="cr-frame" x={f.x} y={f.y} width={f.w} height={f.h} rx="12" />)}
        {hub && frames.flatMap((f) => membersOf(f.name, groups).map((i) => <line key={i} className={i === picked ? "cr-link on" : "cr-link"} x1={f.x + f.w / 2} y1={f.y + 22} x2={spots[i].x} y2={spots[i].y} strokeWidth="1.5" />))}
        {links.filter((l) => !mine(l)).map(line)}{links.filter(mine).map(line)}
        {frames.map((f) => <Title key={f.name} name={f.name} x={f.x + f.w / 2} y={f.y + 18} middle />)}
        {spots.map((s) => <Risk key={s.i} spot={s} chosen={chosen} className={classes("cr-risk", s.i === picked && "on", near.has(s.i) && "near", !lit(s.i) && "dim")} />)}
      </g>
    </Drawing>
  );
}

const membersOf = (name: string, groups: Group[]) => groups.find((g) => g.name === name)?.members ?? [];

const Risk = ({ spot: { i, x, y, r, lines }, chosen, className }: { spot: Spot; chosen: Chosen; className: string }) => (
  <g className={className} {...asRisk(chosen, i)}>
    <circle className="hit" cx={x} cy={y} r={Math.max(r, 14)} /><circle cx={x} cy={y} r={r} />
    <text textAnchor="middle">{lines.map((l, n) => <tspan key={n} x={x} y={y + r + 13 + n * 13}>{l}</tspan>)}</text>
  </g>
);

const NAMES = 236, TREE = 486, W = 1040, ROW = 22;

/** The earlier two risks join, the more similar they are. */
export function TreeDrawing({ similarity, groups, ...chosen }: Grouped) {
  const { picked, lit, risks } = chosen, { merges } = similarity, leaves = similarity.pairs.length;
  const mid: number[] = [];
  let y = 16;
  const bands = groups.map((g) => { const top = y; for (const i of g.members) { mid[i] = y + ROW / 2; y += ROW; } const band = { name: g.name, top, bottom: y }; y += 14; return band; });
  const top = merges.at(-1)![2], x = (height: number) => TREE + (height / top) * (W - TREE - 12);
  const from = (node: number) => (node < leaves ? TREE : x(merges[node - leaves][2]));
  const first = merges.length - groups.length + 1; // from this merge on, two groups join
  const cut = x(((merges[first - 1]?.[2] ?? 0) + (merges[first]?.[2] ?? top)) / 2);
  const own = groups.find((g) => g.members.includes(picked))!.members;
  const lines = merges.map(([a, b, height], m) => {
    mid[leaves + m] = (mid[a] + mid[b]) / 2;
    const mine = m < first && own.includes(leavesUnder(similarity, a)[0]);
    return { m, mine, className: classes("cr-branch", m >= first && "up", mine && "on"), d: `M${from(a)} ${mid[a]}H${x(height)}V${mid[b]}H${from(b)}` };
  });
  return (
    <>
      <Drawing width={W} height={y} min={860} tall label="Tree of similar risks">
        {bands.map((b, g) => <g key={g}><rect className="cr-frame" x="1" y={b.top - 4} width={TREE - 12} height={b.bottom - b.top + 8} rx="10" /><Title name={b.name} x={12} y={b.top + 15} /></g>)}
        {lines.sort((a, b) => Number(a.mine) - Number(b.mine)).map((l) => <path key={l.m} className={l.className} d={l.d} />)}
        <line className="cr-cut" x1={cut} x2={cut} y1="4" y2={y - 8} />
        {groups.flatMap((g) => g.members).map((i) => (
          <g key={i} className={classes("cr-risk", i === picked && "on", !lit(i) && "dim")} {...asRisk(chosen, i)}>
            <rect className="hit" x={NAMES} y={mid[i] - ROW / 2} width={TREE - NAMES - 12} height={ROW} /><circle cx={NAMES + 8} cy={mid[i]} r="4.5" /><text x={NAMES + 20} y={mid[i] + 4}>{risks.categories[i].name}</text>
          </g>
        ))}
      </Drawing>
      <p className="muted">The further left two lines join, the more similar the risks are. The dashed line cuts the tree into the {groups.length} groups you chose.</p>
    </>
  );
}

const Title = ({ name, x, y, middle = false }: { name: string; x: number; y: number; middle?: boolean }) => (
  <text className="cr-title" textAnchor={middle ? "middle" : undefined}>{titleLines(name).map((line, i) => <tspan key={i} x={x} y={y + i * 15}>{line}</tspan>)}</text>
);

const CELL = 15, LEFT = 236, UP = 246;

/** Every pair is a field. `strongest`: the similarity that gets the full colour. */
export function MatrixDrawing({ similarity, groups, strongest, ...chosen }: Grouped & { strongest: number }) {
  const { risks, picked, onPick, lit } = chosen, order = groups.flatMap((g) => g.members), wide = order.length * CELL;
  const name = (i: number) => risks.categories[i].name;
  let start = 0;
  const frames = groups.map((g) => { const at = start; start += g.members.length; return { at, size: g.members.length }; });
  return (
    <>
      <Drawing width={LEFT + wide + 6} height={UP + wide + 6} min={860} tall label="Matrix of similar risks">
        {order.map((i, row) => (
          <g key={i} className={classes("cr-line", i === picked && "on", !lit(i) && "dim")}>
            <text x={LEFT - 8} y={UP + row * CELL + 11} textAnchor="end" {...asRisk(chosen, i)}>{name(i)}</text>
            <text transform={`translate(${LEFT + row * CELL + 11} ${UP - 8}) rotate(-90)`} aria-hidden="true" onClick={() => onPick(i)}>{name(i)}</text>
          </g>
        ))}
        <g aria-hidden="true">{order.flatMap((i, row) => order.map((j, column) => {
          const value = pair(similarity.pairs, i, j), same = i === j;
          return <rect key={`${i}-${j}`} className={same ? "cr-cell same" : "cr-cell"} x={LEFT + column * CELL} y={UP + row * CELL} width={CELL - 1} height={CELL - 1} opacity={lit(i) || lit(j) ? undefined : 0.25}
            style={same ? undefined : { fill: `color-mix(in srgb, var(--cat-1) ${Math.round(Math.min(1, Math.max(0, value) / strongest) * 100)}%, var(--arp-card))` }} onClick={() => onPick(i)} {...(same ? {} : tip(`${value} of 100`, name(i), name(j)))} />;
        }))}</g>
        {frames.map((f) => <rect key={f.at} className="cr-square" x={LEFT + f.at * CELL - 1} y={UP + f.at * CELL - 1} width={f.size * CELL + 1} height={f.size * CELL + 1} />)}
        <rect className="cr-square on" x={LEFT - 1} y={UP + order.indexOf(picked) * CELL - 1} width={wide + 1} height={CELL + 1} />
      </Drawing>
      <p className="muted">Every field is a pair of risks, a stronger colour means more similar. The frames are the {groups.length} groups. Fields of a strong colour outside the frames link two groups.</p>
    </>
  );
}
