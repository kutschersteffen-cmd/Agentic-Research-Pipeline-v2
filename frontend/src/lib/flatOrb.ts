// The landing Orb's geometry (spec linear-a-brand, docs/superpowers/specs/assets/linear-a-brand/marks.json, flatOrb).
// Angles are degrees clockwise from 3 o'clock; `arcs` are [start, length]; `w` is the line width in screen px, `o` the opacity,
// `d` the seconds per turn (0: still), `dir` 1 clockwise or -1 counter, `agent` the angle of an agent dot and `run` arcs
// that show in the run colour; both only while an agent works.
export interface OrbRing {
  r: number;
  arcs?: [number, number][];
  ticks?: true;
  full?: true;
  w?: number;
  o: number;
  d: number;
  dir: 1 | -1;
  agent?: number;
  run?: [number, number][];
}

export const FLAT_ORB_CENTER = 300;
export const FLAT_ORB_RINGS: OrbRing[] = [
  { r: 290, arcs: [[0, 70], [90, 40], [160, 120], [300, 50]], w: 1, o: 0.45, d: 150, dir: 1 },
  { r: 266, ticks: true, o: 0.35, d: 300, dir: -1 },
  { r: 240, arcs: [[20, 110], [150, 30], [210, 95]], w: 1.5, o: 0.7, d: 110, dir: -1, agent: 70 },
  { r: 204, arcs: [[0, 200], [230, 60]], w: 1, o: 0.4, d: 80, dir: 1, run: [[262, 40]] },
  { r: 164, arcs: [[40, 90], [170, 150], [340, 12]], w: 2, o: 0.8, d: 60, dir: -1 },
  { r: 124, arcs: [[0, 260]], w: 1, o: 0.45, d: 44, dir: 1, agent: 200 },
  { r: 84, arcs: [[10, 120], [200, 100]], w: 1.5, o: 0.85, d: 32, dir: -1 },
  { r: 48, full: true, w: 1, o: 0.5, d: 0, dir: 1 },
];
