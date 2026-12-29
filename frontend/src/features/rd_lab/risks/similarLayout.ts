import type { Similarity } from "./api";
import { links, type Group, type Risks } from "./model";

/** Where the risks stand in the drawings of "Similar risks". Names never overlap and groups stay apart. */
export type Spot = { i: number; name: string; lines: string[]; x: number; y: number; r: number };
export type Frame = { name: string; x: number; y: number; w: number; h: number };
export type Link = { value: number; a: number; b: number };
export type Drawn = { spots: Spot[]; frames: Frame[]; links: Link[]; w: number; h: number };

const LETTER = 6.6, LINE = 13, TITLE = 40;

/** The two risks a group is called after stand below each other. */
export const titleLines = (name: string): string[] => name.split(" · ");
const titleWidth = (name: string) => Math.max(...titleLines(name).map((l) => l.length)) * 7.4;

/** A long name in the two lines that are most even. */
export function twoLines(name: string): string[] {
  if (name.length < 14) return [name];
  const words = name.split(" ");
  const cuts = words.slice(1).map((_, i) => [words.slice(0, i + 1).join(" "), words.slice(i + 1).join(" ")]);
  const wide = (lines: string[]) => Math.max(...lines.map((l) => l.length));
  return cuts.length ? cuts.reduce((a, b) => (wide(b) < wide(a) ? b : a)) : [name];
}

const nameOf = (risks: Risks, i: number) => ({ i, name: risks.categories[i].name, lines: twoLines(risks.categories[i].name) });
const middle = (values: number[]) => values.reduce((a, b) => a + b, 0) / Math.max(1, values.length);

/** Each group a box; the boxes stand in rows, roughly where the similarity places them. */
export function boxes(risks: Risks, groups: Group[], positions: Similarity["positions"]): Drawn {
  const packed = groups.map((group) => ({ ...pack(risks, group), cx: middle(group.members.map((i) => positions[i][0])), cy: middle(group.members.map((i) => positions[i][1])) }));
  const rows: (typeof packed)[] = [];
  for (const box of [...packed].sort((a, b) => a.cy - b.cy)) {
    const row = rows.at(-1);
    if (row && row.reduce((sum, b) => sum + b.w + 14, box.w) <= 1080) row.push(box); else rows.push([box]);
  }
  const widths = rows.map((row) => row.reduce((sum, b) => sum + b.w + 14, -14));
  const w = Math.max(...widths);
  const spots: Spot[] = [], frames: Frame[] = [];
  let y = 0;
  rows.forEach((row, r) => {
    let x = (w - widths[r]) / 2;
    for (const box of row.sort((a, b) => a.cx - b.cx)) {
      frames.push({ name: box.name, x, y, w: box.w, h: box.h });
      for (const s of box.spots) spots[s.i] = { ...s, x: s.x + x + 12, y: s.y + y + TITLE + 6 };
      x += box.w + 14;
    }
    y += Math.max(...row.map((b) => b.h)) + 14;
  });
  return { spots, frames, links: [], w, h: y - 14 };
}

/** The risks of one group in rows, the most named first. */
function pack(risks: Risks, { name, members }: Group) {
  const items = [...members].sort((a, b) => risks.named[b].length - risks.named[a].length).map((i) => {
    const base = nameOf(risks, i), r = 5 + Math.sqrt(risks.named[i].length) * 0.85;
    return { ...base, r, w: Math.max(2 * r, ...base.lines.map((l) => l.length * LETTER)) + 14, h: 2 * r + 12 + base.lines.length * 14 };
  });
  const least = titleWidth(name);
  const wide = Math.max(Math.sqrt(items.reduce((sum, p) => sum + p.w * p.h, 0) * 1.7), least, ...items.map((p) => p.w));
  const spots: Spot[] = [];
  let y = 0, w = least;
  for (let from = 0; from < items.length;) {
    let to = from, x = 0;
    while (to < items.length && (to === from || x + items[to].w <= wide)) x += items[to++].w;
    const row = items.slice(from, to), high = Math.max(...row.map((p) => p.r));
    let left = 0;
    for (const p of row) { spots.push({ i: p.i, name: p.name, lines: p.lines, r: p.r, x: left + p.w / 2, y: y + high }); left += p.w; }
    y += Math.max(...row.map((p) => p.h)) + 2 * (high - Math.min(high, ...row.map((p) => p.r)));
    w = Math.max(w, x);
    from = to;
  }
  return { name, spots, w: w + 24, h: y + TITLE + 16 };
}


type Node = Spot & { group: number; half: number; up: number; down: number };

/** How much sooner groups make room sideways than up and down. Which one fits a screen best depends on the groups. */
const SIDEWAYS = [1, 1.15, 1.3, 1.5, 1.7, 2];
const LEFT = -20, RIGHT = 1080; // no group is pushed beyond these: the drawing then fits beside the left pane
const tooLarge = ({ w, h }: Drawn) => Math.max(w / 1150, h / 900);

/** Strong links pull risks together, names push each other away and groups keep their own patch. */
export const network = (risks: Risks, groups: Group[], similarity: Similarity, most: number): Drawn =>
  SIDEWAYS.map((sideways) => settle(risks, groups, similarity, most, sideways)).reduce((a, b) => (tooLarge(b) < tooLarge(a) ? b : a));

function settle(risks: Risks, groups: Group[], similarity: Similarity, most: number, sideways: number): Drawn {
  const nodes: Node[] = [];
  groups.forEach(({ members }, group) => members.forEach((i) => {
    const base = nameOf(risks, i), r = 5 + Math.sqrt(risks.named[i].length) * 0.75;
    nodes[i] = { ...base, r, group, x: 120 + similarity.positions[i][0] * 820, y: 80 + similarity.positions[i][1] * 560, half: Math.max(r, ...base.lines.map((l) => l.length * 3.3)) + 5, up: r + 4, down: r + 6 + base.lines.length * LINE };
  }));
  const strong = links(similarity, most);
  const inGroup = groups.map((g) => g.members.map((i) => nodes[i]));
  for (let step = 0; step < 500; step++) {
    const heat = 1 - step / 500;
    for (const { a, b } of strong) pull(nodes[a], nodes[b], heat);
    gather(inGroup, heat);
    separate(nodes);
    if (step > 100) partGroups(inGroup, groups, sideways);
  }
  for (let step = 0; step < 400 && (separate(nodes) || partGroups(inGroup, groups, sideways)); step++);
  const frames = inGroup.map((members, g) => frame(members, groups[g].name));
  const x0 = Math.min(...frames.map((f) => f.x)), y0 = Math.min(...frames.map((f) => f.y));
  return {
    links: strong, spots: nodes.map((n) => ({ ...n, x: n.x - x0, y: n.y - y0 })), frames: frames.map((f) => ({ ...f, x: f.x - x0, y: f.y - y0 })),
    w: Math.max(...frames.map((f) => f.x + f.w)) - x0, h: Math.max(...frames.map((f) => f.y + f.h)) - y0,
  };
}

function push(a: Node, b: Node, x: number, y: number) { a.x -= x; a.y -= y; b.x += x; b.y += y; }

function pull(a: Node, b: Node, heat: number) {
  const dx = b.x - a.x, dy = b.y - a.y, distance = Math.hypot(dx, dy) || 1;
  const force = (distance - 95) * 0.02 * heat * (a.group === b.group ? 1 : 0.12);
  push(a, b, (-dx / distance) * force, (-dy / distance) * force);
}

function gather(groups: Node[][], heat: number) {
  for (const members of groups) {
    const x = middle(members.map((n) => n.x)), y = middle(members.map((n) => n.y));
    for (const n of members) {
      n.x += (x - n.x) * 0.05 * heat + (530 - n.x) * 0.004 * heat;
      n.y += (y - n.y) * 0.07 * heat + (330 - n.y) * 0.012 * heat;
    }
  }
}

/** Moves overlapping names apart; says whether any did overlap. */
function separate(nodes: Node[]): boolean {
  let moved = false;
  for (let i = 0; i < nodes.length; i++) for (let j = 0; j < i; j++) {
    const a = nodes[i], b = nodes[j], dx = b.x - a.x, dy = b.y - a.y;
    const overX = a.half + b.half - Math.abs(dx), overY = (dy > 0 ? a.down + b.up : b.down + a.up) - Math.abs(dy);
    if (overX <= 0.01 || overY <= 0.01) continue;
    moved = true;
    if (overX < overY * 1.4) push(a, b, ((dx < 0 ? -1 : 1) * overX) / 2, 0); else push(a, b, 0, ((dy < 0 ? -1 : 1) * overY) / 2);
  }
  return moved;
}

/** The frame around a group: room for its names, its title and the space between title and names. */
function frame(members: Node[], name: string): Frame {
  const left = Math.min(...members.map((n) => n.x - n.half)) - 8, right = Math.max(...members.map((n) => n.x + n.half)) + 8;
  const y = Math.min(...members.map((n) => n.y - n.up)) - TITLE, more = Math.max(0, titleWidth(name) + 16 - (right - left)) / 2;
  return { name, x: left - more, y, w: right - left + 2 * more, h: Math.max(...members.map((n) => n.y + n.down)) + 6 - y };
}

/** Moves groups that overlap apart; says whether any did overlap. */
function partGroups(groups: Node[][], names: Group[], prefer: number): boolean {
  let moved = false;
  const frames = groups.map((members, g) => frame(members, names[g].name));
  for (let a = 0; a < frames.length; a++) for (let b = 0; b < a; b++) {
    const p = frames[a], q = frames[b];
    const overX = Math.min(p.x + p.w, q.x + q.w) - Math.max(p.x, q.x) + 10, overY = Math.min(p.y + p.h, q.y + q.h) - Math.max(p.y, q.y) + 10;
    if (overX <= 0.01 || overY <= 0.01) continue;
    moved = true;
    const [left, right] = 2 * q.x + q.w < 2 * p.x + p.w ? [q, p] : [p, q];
    const sideways = overX < overY * prefer && left.x - overX / 4 >= LEFT && right.x + right.w + overX / 4 <= RIGHT;
    const x = sideways ? ((left === q ? -1 : 1) * overX) / 4 : 0, y = sideways ? 0 : ((2 * q.y + q.h < 2 * p.y + p.h ? -1 : 1) * overY) / 4;
    for (const n of groups[a]) { n.x -= x; n.y -= y; }
    for (const n of groups[b]) { n.x += x; n.y += y; }
  }
  groups.forEach((members, g) => {
    const { x, w } = frame(members, names[g].name), inside = x < LEFT ? LEFT - x : Math.min(0, RIGHT - w - x);
    if (inside) for (const n of members) n.x += inside;
  });
  return moved;
}
