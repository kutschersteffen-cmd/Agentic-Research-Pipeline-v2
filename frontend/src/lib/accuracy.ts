import type { Measured } from "../types";

// What a run got right against the values people checked.

type Tally = Measured["learning"];

const share = (yes: number, no: number) => (yes + no === 0 ? "–" : `${((100 * yes) / (yes + no)).toFixed(1)} %`);
export const foundShare = (t: Tally) => share(t.found, t.missed);
export const rightShare = (t: Tally) => share(t.right, t.wrong);
/** Both groups of checked values together. */
export const allValues = ({ learning, held_out }: Measured): Tally =>
  Object.fromEntries((Object.keys(learning) as (keyof Tally)[]).map((k) => [k, learning[k] + held_out[k]])) as Tally;
