import { VERDICTS, type ActivityVerdict } from "./involvement";

const TONE: Record<ActivityVerdict["verdict"], string> = {
  no_statement: "badge-neutral inv-unsaid", involved: "badge-low", limited: "badge-mid inv-open", not_involved_stated: "badge-high", not_involved_derived: "badge-high inv-derived",
};
/** A verdict as its words with the square of its colour. */
export const VerdictText = ({ verdict }: { verdict: ActivityVerdict["verdict"] }) => <span className={`badge ${TONE[verdict]}`}>{VERDICTS[verdict]}</span>;
