// What stands behind a figure when some companies have no data for it (spec six-severe-ux-findings, "No data is not zero").
import { esgCoverage, withFact, type Position } from "./figures";
import { formatCount, formatShare } from "./format";

/** The grey note under the key figures: companies without an ESG score are not checked, they are not clean. `name` stands in front
 * when two portfolios are compared. Null when every company has a score. */
export function esgNote(positions: Position[], name?: string): string | null {
  const { companies: m, rated: n, share } = esgCoverage(positions);
  if (m === 0 || n === m) return null;
  const own = name ? `${name}: ` : "";
  if (n === 0) return `${own}No ESG data for this portfolio. Its ${formatCount(m)} companies are not checked.`;
  return `${own}ESG data for ${formatCount(n)} of ${formatCount(m)} companies, ${formatShare(share)} of the value. The other ${formatCount(m - n)} are not checked.`;
}

/** The small text of a key figure, with the number of companies behind it while others lack the fact. `unit` stays as it is otherwise. */
export function withCompanies(unit: string | undefined, positions: Position[], fact: keyof Position): string | undefined {
  const k = withFact(positions, fact);
  const m = esgCoverage(positions).companies;
  if (k === 0 || k >= m) return unit;
  return [unit, `${formatCount(k)} ${k === 1 ? "company" : "companies"}`].filter(Boolean).join(", ");
}
