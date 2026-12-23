import { DIRECTION } from "./reviews";

/** A direction as a dot and a word; "Analyst decides" is open for a person and amber. */
export function VoteWord({ direction }: { direction: string | null | undefined }) {
  if (!direction) return <span className="pd-quiet">–</span>;
  return <span className="pd-vote" data-vote={direction}>{DIRECTION[direction] ?? direction}</span>;
}
