// How the Proxy Desk pages write numbers (spec proxy-desk-rules-builder, Texts): dollars in bn or m, percentages with one decimal at most.

const decimal = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const one = (n: number): string => decimal.format(Math.round(n * 10) / 10);

export const pct = (n: number | null | undefined): string => (n == null ? "–" : `${one(n)}%`);
export const signedPct = (n: number | null | undefined): string => (n == null ? "–" : `${n > 0 ? "+" : ""}${one(n)}%`);
export const billions = (usd: number | null | undefined): string => (usd == null ? "–" : `$${one(usd / 1e9)}bn`);
export const millions = (usd: number | null | undefined): string => (usd == null ? "–" : `$${one(usd / 1e6)}m`);
export const years = (n: number | null | undefined): string => (n == null ? "–" : `${one(n)} ${n === 1 ? "year" : "years"}`);

const FORM_ITEMS: Record<string, string> = {
  "2.02": "Results of operations", "5.02": "Change of directors or officers", "5.07": "Shareholder vote results", "7.01": "Regulation FD disclosure", "8.01": "Other events",
};

/** What a filing after the proxy statement is about, in words: the 8-K items by name (9.01, the exhibits, says nothing about the content). */
export function laterWhat(form: string, items: string | null): string {
  const named = (items ?? "").split(",").map((i) => i.trim()).filter((i) => i && i !== "9.01").map((i) => FORM_ITEMS[i] ?? `Item ${i}`);
  if (named.length > 0) return named.join(", ");
  return form === "DEFA14A" ? "Additional proxy material" : form === "PX14A6G" ? "Exempt solicitation by a shareholder" : `${form} filing`;
}

/** Whether a direction counts as against management. */
export const isAgainst = (direction: string | null | undefined): boolean => direction === "against" || direction === "withhold" || direction === "abstain";

/** The words for the step of a filings load that runs. */
export const STEP: Record<string, string> = {
  documents: "Storing the filings", figures: "Reading the figures", later_filings: "Listing later filings", facts: "Reading the facts", evaluate: "Evaluating the meeting",
};
