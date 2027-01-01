import type { RunPlan, ThemeCompanies, ThemeState } from "../../theme-builder/themeApi";
import type { Coverage } from "../coverage";

export const SEARCHES = ["narrow", "wide", "every"] as const;

/** The three searches, with the texts of the prototype. Stage 3 has a name of its own in each. */
export const TEXTS = {
  narrow: {
    title: "Narrow search", preselection: "Strict preselection",
    does: "Only companies for which a report or the Company Ledger names the theme.",
    use: "The business has clear, fixed words, and you want a short list quickly.",
    catch: "It misses companies that describe the business in other words.",
  },
  wide: {
    title: "Wide search", preselection: "Loose preselection",
    does: "Also companies that say it in other words, or that only a hint points to. One hit is enough.",
    use: "Companies use many words for the business, or you start a new theme.",
    catch: "The model reads more reports, also ones that do not fit.",
  },
  every: {
    title: "Search every company", preselection: "No preselection",
    does: "Every company with a report or stored information. No preselection.",
    use: "The list is small, or you test whether the search misses somebody.",
    catch: "It needs the most model calls. An earlier run used about nine times as many tokens as a narrow search.",
  },
} as const;

export const STAGES = ["Companies", "Reports and Company Ledger", "Preselection", "The model reads", "You decide"] as const;

/** What stages 1 and 2 say: the companies that pass the filters, and what ARP has of them. */
export interface Numbers { companies: number; report: number; ledger: number; neither: number; fetchable: number }

export function numbersOf(list: ThemeCompanies, coverage: Coverage[] | undefined): Numbers {
  const ids = new Set(list.rows.map((r) => r.company_id));
  const mine = (coverage ?? []).filter((c) => ids.has(c.company_id));
  const none = mine.filter((c) => c.reports === 0 && c.values === 0);
  return {
    companies: ids.size, report: mine.filter((c) => c.reports > 0).length, ledger: mine.filter((c) => c.reports === 0 && c.values > 0).length,
    neither: none.length, fetchable: none.filter((c) => c.fetchable).length,
  };
}

export const companiesText = (n: number) => `${n.toLocaleString("en-US")} ${n === 1 ? "company" : "companies"}`;

/**
 * How many of these companies the model can read: the ones with a stored report or one ARP can fetch. A company the Company Ledger alone knows has
 * nothing for the model to read. A company the coverage does not list counts, so that calls and cost are never counted down by a guess.
 */
export function readableOf(ids: string[], coverage: Coverage[] | undefined): number {
  const by = new Map((coverage ?? []).map((c) => [c.company_id, c]));
  return ids.filter((id) => { const c = by.get(id); return !c || c.reports > 0 || c.fetchable; }).length;
}

/** The calls of the next run, as far as the plan knows them. */
export const callsOf = (plan: RunPlan | undefined, companies: number): number | null => (plan ? plan.calls_per_company * companies : null);
export const callsText = (n: number) => `Up to ${n.toLocaleString("en-US")} model ${n === 1 ? "call" : "calls"}`;
/** The second half of the sentence about calls when the values of the schema are read too; empty without the switch. */
export const valueCallsText = (perActivity: number) => (perActivity > 0 ? `, and about ${perActivity.toLocaleString("en-US")} more for each activity a company is in` : "");

/** How many values the schema asks for each activity: those of the activity with most, with the ones that belong to every activity. */
export function valuesPerActivity(fields: { activity_id?: string | null }[]): number {
  const by = new Map<string, number>();
  let every = 0;
  for (const f of fields) { if (f.activity_id) by.set(f.activity_id, (by.get(f.activity_id) ?? 0) + 1); else every += 1; }
  return Math.max(0, ...by.values()) + every;
}

/** Why the list may not change now, in the words of the server; null when it may. A link to the tab Changes goes with the first one. */
export function keptIn(theme: ThemeState): { text: string; toChanges: boolean } | null {
  if (theme.reviews === "can_start" && theme.last_approved) return { text: "This list is kept in reviews. Start the next review first.", toChanges: true };
  if (theme.reviews === "open" && theme.open_review && theme.open_review.version !== theme.version) return { text: `The review "${theme.open_review.name}" works on version ${theme.open_review.version}.`, toChanges: true };
  return null;
}
