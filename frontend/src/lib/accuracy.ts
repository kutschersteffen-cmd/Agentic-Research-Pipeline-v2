import type { Gain, Measured, OpenError } from "../types";

// What a run got right against the values people checked.

type Tally = Measured["learning"];

const share = (yes: number, no: number) => (yes + no === 0 ? "–" : `${((100 * yes) / (yes + no)).toFixed(1)} %`);
export const foundShare = (t: Tally) => share(t.found, t.missed);
export const rightShare = (t: Tally) => share(t.right, t.wrong);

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

export const VERDICTS: Record<Gain["verdict"], string> = { better: "Better", maybe_chance: "Could be chance", no_better: "No better", worse: "Worse" };

/** "12 more right, 1 fewer": the values on which the two setups differ. */
export const gainText = (g: Gain) => `${g.gained} more right, ${g.lost} fewer`;

const percent = (x: number) => (x < 0.001 ? "under 0.1 %" : `${(100 * x).toFixed(1)} %`);

/** Why the verdict is what it is. */
export function verdictReason(g: Gain): string {
  if (g.more_sure_wrong > 0) return `It lets ${g.more_sure_wrong} more wrong ${g.more_sure_wrong === 1 ? "value" : "values"} through that no person would see.`;
  if (g.gained + g.lost === 0) return "Both setups have the same values right.";
  if (g.lost >= g.gained) return "It loses at least as many right values as it gains.";
  if (g.gained_companies < 2) return "All gains come from one company. That may only be the layout of one report.";
  const again = g.nth > 1 ? `, because this is try ${g.nth} since the last adopted change` : "";
  return `The gains come from ${g.gained_companies} companies. Pure luck gives such a lead in ${percent(g.chance)} of cases. The limit is ${percent(g.limit)}${again}.`;
}
