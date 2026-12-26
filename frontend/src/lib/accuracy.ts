import type { Measured, OpenError } from "../types";

// What a run got right against the values people checked.

type Tally = Measured["learning"];

const share = (yes: number, no: number) => (yes + no === 0 ? "–" : `${((100 * yes) / (yes + no)).toFixed(1)} %`);
export const foundShare = (t: Tally) => share(t.found, t.missed);
export const rightShare = (t: Tally) => share(t.right, t.wrong);
/** Both groups of checked values together. */
export const allValues = ({ learning, held_out }: Measured): Tally =>
  Object.fromEntries((Object.keys(learning) as (keyof Tally)[]).map((k) => [k, learning[k] + held_out[k]])) as Tally;

/** The words of the error causes (backend `yardstick.CAUSES`). */
export const CAUSES: Record<OpenError["cause"], string> = {
  page_not_found: "The search did not find the page",
  picture_page: "The page is a picture without text",
  value_missed: "The page was read, the value was not",
  wrong_answer: "The value is right, what it stands for is not",
  wrong_year: "The value is right, the year is not",
  unit: "The unit was not understood",
  wrong_value: "The value is wrong",
  unsure: "The value is right, but ARP is not sure and asks a person",
};
