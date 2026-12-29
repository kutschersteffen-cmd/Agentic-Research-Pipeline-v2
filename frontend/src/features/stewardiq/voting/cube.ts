import type { S } from "../../../types";
import { FILTER_KEYS, type Filters } from "./filters";

/** Counts votes in the browser. `GET /votes/cube` holds every vote once, folded to meetings and kinds of items; each chart, filter and
 * comparison is counted from it, with the rules of `GET /votes/stats` (spec voting-dashboards, amendment A4). */

export type Cube = S["Cube"];
export type Kind = Cube["kinds"][number];

/** What the votes can be grouped by. */
export type Dimension =
  | "year" | "month" | "category" | "region" | "sector" | "country" | "vote" | "proponent" | "meeting_type" | "company"
  | "fund" | "legal_entity" | "pillar" | "topic" | "area" | "guideline" | "source";

export const OWN = "vds";
export const FILED = "npx_urth_demo";

type Meeting = {
  source: string;
  date: string;
  year: string;
  company: number;
  country: string;
  region: string;
  type: string | null;
  funds: number[];
  /** The kinds of its items and how many of each. */
  items: [kind: number, count: number][];
};

export type Votes = Pick<Cube, "funds" | "companies" | "kinds"> & { meetings: Meeting[]; hasOwn: boolean; hasFiled: boolean };

export function votesOf(cube: Cube): Votes {
  const meetings = cube.meetings.map(([source, date, company, country, region, type, funds, flat]): Meeting => ({
    source, date: date ?? "", year: (date ?? "").slice(0, 4), company, country, region, type, funds,
    items: Array.from({ length: flat.length / 2 }, (_, i) => [flat[2 * i], flat[2 * i + 1]]),
  }));
  const stored = new Set(meetings.map((m) => m.source));
  return { funds: cube.funds, companies: cube.companies, kinds: cube.kinds, meetings, hasOwn: stored.has(OWN), hasFiled: stored.has(FILED) };
}

export type Counts = {
  meetings: number;
  items: number;
  against: number;
  for: number;
  /** Items with a vote other than `do_not_vote`. */
  cast: number;
  /** Each meeting counts once for every selected fund that voted there. */
  fundVotes: number;
  /** Items with a published reason. */
  reasons: number;
};
const nothing = (): Counts => ({ meetings: 0, items: 0, against: 0, for: 0, cast: 0, fundVotes: 0, reasons: 0 });

/** The part of the votes that passes the filters. */
export type Selected = { votes: Votes; meetings: Meeting[] };

const ofKind: Partial<Record<Dimension, (k: Kind) => (string | null)[]>> = {
  category: (k) => k.category,
  vote: (k) => [k.vote],
  proponent: (k) => [k.proponent],
  pillar: (k) => [k.pillar],
  topic: (k) => [k.topic],
  area: (k) => [k.area],
  guideline: (k) => k.guidelines,
};

function ofMeeting(votes: Votes, dimension: Dimension, m: Meeting): (string | null)[] {
  switch (dimension) {
    case "year": return [m.year];
    case "month": return [String(Number(m.date.slice(5, 7)))];
    case "country": return [m.country];
    case "region": return [m.region];
    case "sector": return [votes.companies[m.company].sector];
    case "meeting_type": return [m.type];
    case "company": return [companyKey(votes.companies[m.company])];
    case "source": return [m.source];
    case "fund": return m.source === FILED ? [FILED] : m.funds.map((f) => votes.funds[f].fund_id);
    case "legal_entity": return m.source === FILED ? [FILED] : m.funds.map((f) => votes.funds[f].legal_entity);
    default: return [];
  }
}

/** A company is its ISIN, without one its name. */
export const companyKey = (c: Cube["companies"][number]) => c.isin ?? c.name;

/** Whether a company answers to one of the names or ISINs. */
const isCompany = (c: Cube["companies"][number], asked: string[]) => asked.some((a) => a === c.isin || c.names.includes(a));

export function select(votes: Votes, filters: Filters): Selected {
  const active = FILTER_KEYS.filter((key) => filters[key]?.length);
  const kindKeys = active.filter((key) => key in ofKind);
  const meetingKeys = active.filter((key) => !(key in ofKind) && !["fund", "legal_entity", "company"].includes(key));
  const passes = votes.kinds.map((k) =>
    (!filters.against_only || k.against) && kindKeys.every((key) => ofKind[key]!(k).some((v) => v !== null && filters[key]!.includes(v))));
  const companies = filters.company?.length ? votes.companies.map((c) => isCompany(c, filters.company!)) : null;
  const picked = filters.fund?.length || filters.legal_entity?.length
    ? new Set(votes.funds.flatMap((f, i) => (filters.fund?.includes(f.fund_id) || filters.legal_entity?.includes(f.legal_entity ?? "") ? [i] : [])))
    : null;
  const sources = sourcesOf(votes, filters);
  const meetings = votes.meetings.flatMap((m) => {
    if (sources && !sources.includes(m.source)) return [];
    if (companies && !companies[m.company]) return [];
    if (!meetingKeys.every((key) => ofMeeting(votes, key, m).some((v) => v !== null && filters[key]!.includes(v)))) return [];
    const funds = picked ? m.funds.filter((f) => picked.has(f)) : m.funds;
    if (picked && !funds.length) return [];
    const items = m.items.filter(([kind]) => passes[kind]);
    return items.length ? [{ ...m, funds, items }] : [];
  });
  return { votes, meetings };
}

/** Every year with a stored vote of the source. */
export const yearsOfSource = (votes: Votes, source: string) => [...new Set(votes.meetings.flatMap((m) => (m.source === source && m.year ? [m.year] : [])))].sort();

/** The filters after a click on one group of a chart. */
export function narrowed(filters: Filters, group: Dimension, key: string): Filters {
  if (key === FILED) return { ...filters, source: [FILED] }; // the index fund is a source, not one of the funds
  return { ...filters, [group]: [key], ...(group === "guideline" && { against_only: true }) }; // a guideline is counted for votes against
}

/** Which votes are read: the chosen source; else our own and not also the filed ones of the index fund (null: every source). */
function sourcesOf(votes: Votes, filters: Pick<Filters, "source">): string[] | null {
  if (filters.source?.includes("all")) return null;
  if (filters.source?.length) return filters.source;
  return votes.hasOwn && votes.hasFiled ? [...new Set(votes.meetings.map((m) => m.source))].filter((s) => s !== FILED) : null;
}

/** Whether the votes shown are the filed ones of the index fund. */
export const showsFiled = (votes: Votes, filters: Pick<Filters, "source">) =>
  (sourcesOf(votes, filters) ?? (votes.hasOwn ? [OWN] : [FILED])).every((s) => s === FILED);

export type Group = { keys: string[]; counts: Counts };

const folded = new WeakMap<Selected, Map<string, Group[]>>();
/** The votes of each group, or of each pair of groups. An item with two categories, or a meeting of two funds, counts in both groups;
 * what has no value (an item without a topic) counts in none. Counted once per selection, however many widgets ask for it. */
export function fold(selected: Selected, dimensions: Dimension[]): Group[] {
  const done = folded.get(selected) ?? new Map<string, Group[]>();
  folded.set(selected, done);
  const id = dimensions.join();
  const groups = done.get(id) ?? counted(selected, dimensions);
  done.set(id, groups);
  return [...groups];
}

type Sums = Pick<Counts, "items" | "against" | "for" | "cast" | "reasons">;
const summed = new WeakMap<[number, number][], Sums>();
/** The items of a meeting, counted once: every grouping that does not look at the kind of an item starts from here. */
function sumsOf(kinds: Kind[], items: [number, number][]): Sums {
  const known = summed.get(items);
  if (known) return known;
  const sums = nothing();
  for (const [kind, count] of items) add(sums, kinds[kind], count);
  summed.set(items, sums);
  return sums;
}

function add(c: Sums, k: Kind, count: number) {
  c.items += count;
  if (k.against) c.against += count;
  if (k.vote === "for") c.for += count;
  if (k.vote !== null && k.vote !== "do_not_vote") c.cast += count;
  if (k.reason) c.reasons += count;
}

function counted({ votes, meetings }: Selected, dimensions: Dimension[]): Group[] {
  const kindValues = dimensions.map((d) => (ofKind[d] ? votes.kinds.map((k) => ofKind[d]!(k)) : null));
  const groups = new Map<string, Group>();
  const groupOf = (keys: string[]) => {
    const id = keys.join("\u0001");
    let group = groups.get(id);
    if (!group) groups.set(id, group = { keys, counts: nothing() });
    return group;
  };
  const groupsOf = (kind: number, meetingValues: ((string | null)[] | null)[]) => {
    let keys: string[][] = [[]];
    dimensions.forEach((d, i) => {
      // a guideline can also be named for an item we supported; the dimension counts votes against only
      const values = d === "guideline" && !votes.kinds[kind].against ? [] : (kindValues[i]?.[kind] ?? meetingValues[i]!);
      keys = keys.flatMap((done) => values.flatMap((v) => (v === null ? [] : [[...done, v]])));
    });
    return keys.map(groupOf);
  };
  // Many meetings share the same year, region and so on: their groups are looked up once per kind of item, or once where the kind makes no difference.
  const byKind = kindValues.some(Boolean);
  const known = new Map<string, Group[][]>();
  const lastMeeting = new Map<Group, Meeting>(); // a meeting counts once per group
  for (const m of meetings) {
    const meetingValues = dimensions.map((d) => (ofKind[d] ? null : distinct(ofMeeting(votes, d, m))));
    const alike = meetingValues.map(textOf).join("\u0001");
    let ofKinds = known.get(alike);
    if (!ofKinds) known.set(alike, ofKinds = []);
    const meetingIn = (group: Group) => {
      group.counts.meetings += 1;
      group.counts.fundVotes += fundVotes(votes, m, dimensions, group.keys);
    };
    if (!byKind) {
      const sums = sumsOf(votes.kinds, m.items);
      for (const group of (ofKinds[0] ??= groupsOf(0, meetingValues))) {
        const c = group.counts;
        c.items += sums.items;
        c.against += sums.against;
        c.for += sums.for;
        c.cast += sums.cast;
        c.reasons += sums.reasons;
        meetingIn(group);
      }
      continue;
    }
    for (const [kind, count] of m.items) {
      for (const group of (ofKinds[kind] ??= groupsOf(kind, meetingValues))) {
        add(group.counts, votes.kinds[kind], count);
        if (lastMeeting.get(group) === m) continue;
        lastMeeting.set(group, m);
        meetingIn(group);
      }
    }
  }
  return [...groups.values()];
}

/** Its values as one text; one value alone, by far the most common, is taken as it is. */
const textOf = (values: (string | null)[] | null) => (values?.length === 1 ? values[0] ?? "\u0000" : (values?.map((v) => v ?? "\u0000").join("\u0002") ?? ""));
const distinct = <T,>(values: T[]): T[] => (values.length > 1 ? [...new Set(values)] : values);

/** How many of the funds of a group voted at a meeting; the filed votes are those of one fund. */
function fundVotes(votes: Votes, m: Meeting, dimensions: Dimension[], keys: string[]): number {
  if (m.source === FILED || dimensions.includes("fund")) return 1;
  const entity = dimensions.indexOf("legal_entity");
  return entity < 0 ? m.funds.length : m.funds.filter((f) => votes.funds[f].legal_entity === keys[entity]).length;
}

export const totals = (selected: Selected): Counts => fold(selected, [])[0]?.counts ?? nothing();
