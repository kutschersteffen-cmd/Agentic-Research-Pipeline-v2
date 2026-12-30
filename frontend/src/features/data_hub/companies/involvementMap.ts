import type { ActivityVerdict, Block, Overview, Rules } from "./involvement";

// What the evidence map and the source trail read from the API's answer (spec involvement-evidence-map). No verdict is worked out here.

type Fit = ActivityVerdict["fits"][number];
export type Verdict = ActivityVerdict["verdict"];
export type Cell = "sold" | "possible" | "none" | "undescribed" | "unjudged";

/** The verdicts in the order of the bar and of the rows, each with its word in the bar. */
export const BAR: [Verdict, string][] = [["involved", "involved"], ["limited", "incomplete"], ["not_involved_stated", "denied"], ["not_involved_derived", "derived"], ["no_statement", "no statement"]];
export const CELLS: Record<Cell, string> = { sold: "names it as sold", possible: "could contain it", none: "no room for it", undescribed: "not described", unjudged: "not judged" };
const LEVELS = ["low", "medium", "high"];

export const segmentsOf = (o: Overview): Block[] => o.blocks.filter((b) => b.kind === "segment");

/** What one description says about one activity. Until the rules are loaded only a high confidence closes a segment. */
export function cellOf(block: Block, fit: Fit | undefined, rules: Rules | undefined): Cell {
  if (!block.text) return "undescribed";
  if (!fit || fit.answer === "unclear") return "unjudged";
  if (fit.answer === "stated") return "sold";
  const unsure = fit.answer === "unlikely" && LEVELS.indexOf(fit.level ?? "high") < LEVELS.indexOf(rules?.min_confidence ?? "high");
  return fit.answer === "possible" || unsure ? "possible" : "none";
}

/** A segment's share of group revenue in percent; null without an amount or a group revenue in the same unit. */
export function shareOf({ amount }: Block, group: Overview["group_revenue"]): number | null {
  return amount && group && group.value > 0 && amount.unit === group.unit ? (amount.value / group.value) * 100 : null;
}
export const shareText = (n: number): string => (n < 10 ? `${n.toFixed(1)} %` : `${Math.round(n)} %`);

/** The column "In the report": the first of these that applies. The segments have their own columns, so items made from a fit are left out. */
export function reportOf({ items: all, search }: ActivityVerdict): { text: string; sign?: "for" | "against" } {
  const items = all.filter((i) => i.kind !== "fit");
  const counting = items.filter((i) => !i.rejected_by);
  const page = (effect: "for" | "against") => { const found = counting.find((i) => i.effect === effect && i.page); return found ? `, p. ${found.page}` : ""; };
  if (counting.some((i) => i.effect === "for")) return { text: `Sells it${page("for")}`, sign: "for" };
  if (counting.some((i) => i.effect === "against")) return { text: `Denied${page("against")}`, sign: "against" };
  const open = counting.filter((i) => i.effect === "open").length;
  if (open) return { text: `${open} to check` };
  if (counting.length < items.length) return { text: `${items.length - counting.length} rejected` };
  if (!search) return { text: "Not searched" };
  if (search.sorts.sells) return { text: "Sales only in an older report" };
  if (search.sorts.unsorted) return { text: `${search.sorts.unsorted} not read, older report` };
  return { text: search.passages ? `${search.passages} read, no sale` : "Word not found" };
}
