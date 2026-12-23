import type { S } from "../../../types";
import type { Counts, Dimension } from "./cube";
import { count, percent } from "./names";

export type Measure = S["Widget"]["measure"];

type Rule = { label: string; /** For a narrow column, where several measures stand beside each other. */ short?: string; of: (c: Counts, all: Counts) => number | null; percent?: boolean };
const share = (part: number, whole: number) => (whole ? (100 * part) / whole : null);

export const MEASURES: Record<Measure, Rule> = {
  items: { label: "Items voted", of: (c) => c.items },
  meetings: { label: "Meetings", of: (c) => c.meetings },
  fund_votes: { label: "Fund votes (funds × meetings)", short: "Fund votes", of: (c) => c.fundVotes },
  voted: { label: "Items with a vote cast", of: (c) => c.cast },
  against_management: { label: "Votes against management", short: "Items against", of: (c) => c.against },
  against_pct: { label: "Against management, %", short: "Share against", of: (c) => share(c.against, c.items), percent: true },
  for_pct: { label: "Votes for, %", short: "Share for", of: (c) => share(c.for, c.cast), percent: true },
  share_pct: { label: "Share of all items, %", short: "Share of items", of: (c, all) => share(c.items, all.items), percent: true },
  with_reason: { label: "Items with a published reason", of: (c) => c.reasons },
};

export const formatOf = (measure: Measure) => (MEASURES[measure].percent ? percent : count);

/** Dimensions of the meeting itself: every meeting is in one group only, so meetings add up. */
const PER_MEETING: Dimension[] = ["year", "month", "country", "region", "sector", "company", "meeting_type", "source"];

const PER_FUND: Dimension[] = ["fund", "legal_entity"];

/** Whether the groups of a chart add up to a whole, so that parts of it can be drawn. */
export function addsUp(measure: Measure, dimensions: Dimension[]): boolean {
  if (measure === "against_pct" || measure === "for_pct") return false;
  if (measure === "fund_votes") return dimensions.every((d) => PER_MEETING.includes(d) || PER_FUND.includes(d));
  return measure !== "meetings" || dimensions.every((d) => PER_MEETING.includes(d));
}
