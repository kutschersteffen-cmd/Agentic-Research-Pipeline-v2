import { shareOf } from "./company";
import { FILED, OWN, fold, select, totals, type Counts, type Dimension, type Selected, type Votes } from "./cube";
import type { Filters } from "./filters";

/** Our votes beside the filed votes of the index fund at the same meetings, or beside our own average. */

export const COMPARE_BY = ["region", "sector", "country", "category", "topic", "company"] as const satisfies readonly Dimension[];
export type CompareBy = (typeof COMPARE_BY)[number];
export const COMPARE_LABEL: Record<CompareBy, string> = { region: "Region", sector: "Sector", country: "Market", category: "Proposal category", topic: "Topic", company: "Company" };
export type Comparing = {
  with: "filed" | "own";
  by: CompareBy;
  /** Our own average although the index fund was asked for: the filing sorts items into other categories. */
  forced: boolean;
};

/** What the address asks for (`compare`, `by`), as far as the votes allow it. */
export function comparingOf(compare: string | null, asked: string | null, votes: Votes): Comparing {
  const by = COMPARE_BY.find((d) => d === asked) ?? "region";
  const own = compare === "own" || !votes.hasFiled;
  return { by, with: own || by === "category" ? "own" : "filed", forced: !own && by === "category" };
}

export type Gap = { key: string; items: number; ours: number; other: number; /** In percentage points; above zero we are more critical. */ gap: number };
export type Benchmark = {
  /** Meetings compared: with the index fund only those where both voted. */
  meetings: number;
  ours: Counts;
  /** The share against of the index fund at the same meetings, or of all our votes in the period. */
  other: number | null;
  /** The widest gap first. */
  rows: Gap[];
};

/** Fewer own items than this say nothing about a group. A country is compared with our own average from 100 items on. */
const leastItems = (by: CompareBy, own: boolean) => ({ company: 8, country: own ? 100 : 30, topic: 5, region: 1, sector: 1, category: 1 })[by];

const placeAndDay = (m: Selected["meetings"][number]) => `${m.company} ${m.date}`;

/** Our votes of the selection and the filed ones at the same meetings: the same ISIN on the same date. */
function bothVoted(votes: Votes, filters: Filters): { ours: Selected; filed: Selected; meetings: number } {
  const own = select(votes, { ...filters, source: [OWN] }).meetings.filter((m) => votes.companies[m.company].isin);
  const ownAt = new Map(own.map((m) => [placeAndDay(m), m]));
  const filed = votes.meetings.flatMap((m) => {
    const same = m.source === FILED ? ownAt.get(placeAndDay(m)) : undefined;
    return same ? [{ ...m, country: same.country, region: same.region }] : []; // one meeting stands in one region
  });
  const filedAt = new Set(filed.map(placeAndDay));
  return { ours: { votes, meetings: own.filter((m) => filedAt.has(placeAndDay(m))) }, filed: { votes, meetings: filed }, meetings: filedAt.size };
}

/** `filters`: year, region and sector. */
export function benchmarkOf(votes: Votes, filters: Filters, comparing: Pick<Comparing, "with" | "by">): Benchmark {
  const { by } = comparing;
  const own = comparing.with === "own";
  const pair = own ? null : bothVoted(votes, filters);
  const ours = pair?.ours ?? select(votes, { ...filters, source: [OWN] });
  const all = totals(ours);
  const other = shareOf(totals(pair?.filed ?? select(votes, { year: filters.year, source: [OWN] })));
  const theirs = pair && new Map(fold(pair.filed, [by]).map((g) => [g.keys[0], shareOf(g.counts)]));
  const rows = fold(ours, [by]).flatMap(({ keys: [key], counts }): Gap[] => {
    const share = shareOf(counts);
    const compared = theirs ? (theirs.get(key) ?? null) : other;
    if (share === null || compared === null || counts.items < leastItems(by, own)) return [];
    return [{ key, items: counts.items, ours: share, other: compared, gap: share - compared }];
  });
  rows.sort((a, b) => Math.abs(b.gap) - Math.abs(a.gap) || b.items - a.items || a.key.localeCompare(b.key));
  return { meetings: pair?.meetings ?? all.meetings, ours: all, other, rows };
}

export type YearShares = { year: string; items: number; ours: number | null; other: number | null };
/** Both shares year by year, for the region and sector chosen. */
export function sharesByYear(votes: Votes, { region, sector }: Filters, comparing: Pick<Comparing, "with" | "by">): YearShares[] {
  const years = [...new Set(votes.meetings.flatMap((m) => (m.source === OWN && m.date ? [m.date.slice(0, 4)] : [])))].sort();
  return years.map((year) => {
    const { ours, other } = benchmarkOf(votes, { region, sector, year: [year] }, comparing);
    return { year, items: ours.items, ours: shareOf(ours), other };
  });
}
