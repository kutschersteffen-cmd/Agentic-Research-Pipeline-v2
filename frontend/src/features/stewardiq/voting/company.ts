import type { Line } from "./api";
import { FILED, OWN, companyKey, fold, select, totals, type Dimension, type Selected, type Votes } from "./cube";
import type { Filters } from "./filters";
import { breachesByCompany, breachesOf } from "./repeated";

/** One company: who it is in the votes, what it is compared with, and its votes against from meeting to meeting. */

export type Company = {
  key: string;
  name: string;
  isin: string | null;
  sector: string | null;
  region: string | null;
  country: string | null;
  /** The names of the funds that voted at its meetings. */
  funds: string[];
  /** Our own votes; only the filed ones of the index fund when we hold none. */
  source: string;
  /** Selects its votes. */
  filters: Filters;
};

const known = (value: string | null) => (value && value !== "Unknown" ? value : null);
const lower = (text: string) => text.trim().toLowerCase();

/** The company with this name or ISIN, in capitals or not. */
export function findCompany(votes: Votes, asked: string): Company | null {
  const wanted = lower(asked);
  const at = votes.companies.findIndex((c) => lower(c.isin ?? "") === wanted || c.names.some((n) => lower(n) === wanted));
  if (at < 0) return null;
  const { name, names, isin, sector } = votes.companies[at];
  const all = votes.meetings.filter((m) => m.company === at);
  if (!all.length) return null;
  const own = all.filter((m) => m.source === OWN);
  const meetings = own.length ? own : all;
  const newest = meetings.reduce((a, b) => (b.date > a.date ? b : a));
  const { source } = newest;
  return {
    key: companyKey({ name, names, isin, sector }), name, isin, sector: known(sector), region: known(newest.region), country: known(newest.country), source,
    funds: [...new Set(meetings.flatMap((m) => m.funds))].sort((a, b) => a - b).map((f) => votes.funds[f].name),
    filters: { company: isin ? [isin] : names, source: [source] },
  };
}

/** The company the page starts with: the one with the most repeated breaches, else that of the first meeting. */
export function firstCompany(votes: Votes): Company | null {
  if (!votes.meetings.length) return null;
  return findCompany(votes, breachesByCompany(breachesOf(votes, {}))[0]?.company ?? companyKey(votes.companies[votes.meetings[0].company]));
}

export type Hit = { key: string; name: string; isin: string | null };
const MOST_HITS = 50;

/** Companies whose name or ISIN contains the text; those that start with it come first. Filed votes alone do not make a company of ours. */
export function searchCompanies(votes: Votes, text: string): Hit[] {
  const wanted = lower(text);
  const voted = new Set(votes.meetings.flatMap((m) => (votes.hasOwn && m.source !== OWN ? [] : [m.company])));
  const rank = (name: string) => (name.startsWith(wanted) ? 0 : name.includes(` ${wanted}`) ? 1 : name.includes(wanted) ? 2 : 3);
  return votes.companies
    .flatMap((c, i) => {
      const best = Math.min(...[...c.names, c.isin ?? ""].map((n) => rank(lower(n))));
      return voted.has(i) && best < 3 ? [{ best, key: companyKey(c), name: c.name, isin: c.isin }] : [];
    })
    .sort((a, b) => a.best - b.best || a.name.localeCompare(b.name))
    .slice(0, MOST_HITS)
    .map(({ key, name, isin }) => ({ key, name, isin }));
}

/** The share against management in percent, null without a vote. */
export const shareOf = ({ against, items }: { against: number; items: number }) => (items ? (100 * against) / items : null);

/** The votes on all companies of its sector in its region, or null when the data names no sector or region. */
export function sectorOf(votes: Votes, { sector, region, source }: Company, year?: string[]): Selected | null {
  return sector && region ? select(votes, { sector: [sector], region: [region], source: [source], year }) : null;
}
export const averageOf = (votes: Votes, { source }: Company, year?: string[]) => shareOf(totals(select(votes, { source: [source], year })));
export const everyYear = (votes: Votes, { source }: Company) => [...new Set(votes.meetings.flatMap((m) => (m.source === source && m.date ? [m.date.slice(0, 4)] : [])))].sort();

/** The share against of the filed votes of the index fund at the meetings of the selection. */
export function filedShare(votes: Votes, { filters }: Company, { meetings }: Selected): number | null {
  const dates = new Set(meetings.map((m) => m.date));
  const filed = select(votes, { ...filters, source: [FILED] });
  return shareOf(totals({ votes, meetings: filed.meetings.filter((m) => dates.has(m.date)) }));
}

export type Peer = { key: string; items: number; share: number; self: boolean };
export type PeerChoice = "largest" | "ends";
const PEERS_FROM = 30;
const ENDS = 5;
const LARGEST = 8;

/** The company among those of its sector and region: the ones with the most items, or the five highest and five lowest shares. */
export function peersOf(votes: Votes, company: Company, choice: PeerChoice): { peers: Peer[]; of: number } {
  const sector = sectorOf(votes, company);
  if (!sector) return { peers: [], of: 0 };
  const all = fold(sector, ["company"]).map(({ keys: [key], counts }): Peer => ({ key, items: counts.items, share: shareOf(counts)!, self: key === company.key }));
  const byShare = (a: Peer, b: Peer) => b.share - a.share || b.items - a.items || a.key.localeCompare(b.key);
  const others = all.filter((p) => !p.self && p.items >= PEERS_FROM).sort(byShare);
  const chosen = choice === "ends" ? [...others.slice(0, ENDS), ...others.slice(ENDS).slice(-ENDS)] : [...others].sort((a, b) => b.items - a.items || byShare(a, b)).slice(0, LARGEST);
  return { peers: [...chosen, ...all.filter((p) => p.self)].sort(byShare), of: others.length };
}

/** The items per value of a dimension: against management, for, and all. */
export function countsBy(selected: Selected, dimension: Dimension) {
  return fold(selected, [dimension]).map(({ keys: [key], counts }) => ({ key, items: counts.items, against: counts.against, rest: counts.items - counts.against }));
}

/** Its votes, the oldest meeting first. */
export type MeetingVotes = { id: string; date: string; type: string | null; lines: Line[]; against: number };
export function meetingsOf(lines: Line[]): MeetingVotes[] {
  const meetings = new Map<string, MeetingVotes>();
  for (const line of lines) {
    const meeting = meetings.get(line.meeting_id) ?? { id: line.meeting_id, date: line.meeting_date ?? "", type: line.meeting_type, lines: [], against: 0 };
    meeting.lines.push(line);
    if (line.against_management) meeting.against += 1;
    meetings.set(meeting.id, meeting);
  }
  return [...meetings.values()].sort((a, b) => a.date.localeCompare(b.date) || a.id.localeCompare(b.id));
}

export type ItemChoice = "against" | "repeated" | "reason" | "all";

/** In which meetings each item was voted against. */
export function againstAt(meetings: MeetingVotes[]): Map<string, MeetingVotes[]> {
  const found = new Map<string, MeetingVotes[]>();
  for (const m of meetings) for (const issue of new Set(m.lines.filter((l) => l.against_management).map((l) => l.issue))) found.set(issue, [...(found.get(issue) ?? []), m]);
  return found;
}

export type Reason = { id: string; expects: string; /** No published reason names it; it follows from the type of item. */ derived: boolean; at: Map<string, Line[]> };
/** The guidelines we voted against the company under, with the items per meeting; those that come back most first. */
export function reasonsOf(meetings: MeetingVotes[]): Reason[] {
  const reasons = new Map<string, Reason>();
  for (const m of meetings) for (const line of m.lines) {
    if (!line.against_management) continue;
    for (const g of new Map(line.guidelines.map((x) => [x.id, x])).values()) {
      const reason = reasons.get(g.id) ?? { id: g.id, expects: g.expects, derived: true, at: new Map() };
      if (g.section !== null) reason.derived = false;
      reason.at.set(m.id, [...(reason.at.get(m.id) ?? []), line]);
      reasons.set(g.id, reason);
    }
  }
  const items = (r: Reason) => [...r.at.values()].reduce((n, l) => n + l.length, 0);
  return [...reasons.values()].sort((a, b) => b.at.size - a.at.size || items(b) - items(a) || a.id.localeCompare(b.id));
}

/** The items a meeting shows for the choice. */
export function shownItems(meetings: MeetingVotes[], choice: ItemChoice): (m: MeetingVotes) => Line[] {
  if (choice === "all") return (m) => m.lines;
  const against = (m: MeetingVotes) => m.lines.filter((l) => l.against_management);
  if (choice === "against") return against;
  if (choice === "repeated") { const at = againstAt(meetings); return (m) => against(m).filter((l) => at.get(l.issue)!.length > 1); }
  const again = new Set(reasonsOf(meetings).filter((r) => r.at.size > 1).map((r) => r.id));
  return (m) => against(m).filter((l) => l.guidelines.some((g) => again.has(g.id)));
}

/** Each item voted against with the same one at the next meeting we voted against it. */
export function linksOf<T extends { line: Line }>(columns: T[][]): { from: T; to: T }[] {
  const last = new Map<string, T>();
  const links: { from: T; to: T }[] = [];
  for (const column of columns) {
    const first = new Map<string, T>();
    for (const item of column) if (item.line.against_management && !first.has(item.line.issue)) first.set(item.line.issue, item);
    for (const [issue, to] of first) {
      const from = last.get(issue);
      if (from) links.push({ from, to });
      last.set(issue, to);
    }
  }
  return links;
}
