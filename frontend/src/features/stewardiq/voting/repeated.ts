import type { S } from "../../../types";
import { companyKey, fold, select, type Selected, type Votes, OWN } from "./cube";
import type { Filters } from "./filters";

/** Votes against that come back: the same subject in two or more years (breaches), the same item at two or more meetings (repeats).
 * Both look at our own votes of all years, whatever year is chosen (spec voting-dashboards, A9). */

/** Subjects that are judged case by case, so that voting against twice breaks no rule. */
const CASE_BY_CASE = [
  "gov.shareholder_proposals", "social.shareholder_proposals", "climate.shareholder_proposals", "climate.say_on_climate",
  "capital.mergers_acquisitions", "general.default_management",
];

export type Breach = {
  company: string;
  area: string;
  /** Items voted against per year. */
  years: Record<string, number>;
  items: number;
};

const allYears = (filters: Filters): Filters => ({ ...filters, year: undefined, month: undefined, source: [OWN] });

const known = new WeakMap<Votes, Map<string, Breach[]>>();
/** The year does not change them, so they are looked for once per other filters. */
export function breachesOf(votes: Votes, filters: Filters): Breach[] {
  const asked = allYears(filters);
  const done = known.get(votes) ?? new Map<string, Breach[]>();
  known.set(votes, done);
  const id = JSON.stringify(asked);
  const breaches = done.get(id) ?? breachesIn(votes, asked);
  done.set(id, breaches);
  return breaches;
}

function breachesIn(votes: Votes, filters: Filters): Breach[] {
  const found = new Map<string, Breach>();
  for (const { keys: [company, area, year], counts } of fold(select(votes, { ...filters, against_only: true }), ["company", "area", "year"])) {
    if (!year || CASE_BY_CASE.includes(area)) continue;
    const key = `${company}\u0001${area}`;
    const breach = found.get(key) ?? { company, area, years: {}, items: 0 };
    breach.years[year] = counts.against;
    breach.items += counts.against;
    found.set(key, breach);
  }
  return [...found.values()].filter((b) => yearsOf(b) > 1)
    .sort((a, b) => yearsOf(b) - yearsOf(a) || b.items - a.items || a.company.localeCompare(b.company) || a.area.localeCompare(b.area));
}
export const yearsOf = (b: Breach) => Object.keys(b.years).length;

/** The companies with their breaches: most subjects first, then most years, then most items. */
export function breachesByCompany(breaches: Breach[]): { company: string; breaches: Breach[] }[] {
  const companies = new Map<string, Breach[]>();
  for (const b of breaches) companies.set(b.company, [...(companies.get(b.company) ?? []), b]);
  const sum = (list: Breach[], of: (b: Breach) => number) => list.reduce((a, b) => a + of(b), 0);
  return [...companies].map(([company, list]) => ({ company, breaches: list }))
    .sort((a, b) => b.breaches.length - a.breaches.length || sum(b.breaches, yearsOf) - sum(a.breaches, yearsOf) || sum(b.breaches, (x) => x.items) - sum(a.breaches, (x) => x.items));
}

export type Repeats = S["Repeats"];
export type Repeat = Repeats["items"][number];

/** The filters a repeated item can answer to. */
const REPEAT_FILTERS = ["country", "sector", "region", "company", "category", "pillar", "area", "fund", "legal_entity"] as const;
export const isFiltered = (filters: Filters) => REPEAT_FILTERS.some((key) => filters[key]?.length);

export function repeatsIn(votes: Votes, repeats: Repeats, filters: Filters): Repeat[] {
  const { country, sector, region, company, fund, legal_entity, category, pillar, area } = filters;
  const { meetings }: Selected = select(votes, { country, sector, region, company, fund, legal_entity, source: [OWN] });
  const companies = new Set(meetings.map((m) => companyKey(votes.companies[m.company])));
  return repeats.items.filter((r) =>
    companies.has(r.isin ?? r.company) && (!pillar?.length || pillar.includes(r.pillar)) && (!area?.length || area.includes(r.area))
    && (!category?.length || r.category.some((c) => category.includes(c))));
}
export const timesAgainst = (r: Repeat) => r.meetings.filter((m) => m.against).length;
