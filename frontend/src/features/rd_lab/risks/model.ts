import type { Category, Company, Overview, Similarity } from "./api";

/** What the screens work out from the overview: who names what, how close companies are, and which risks belong together. */
export type Risks = Overview & {
  at: Map<string, number>; // place of a category by its key
  sectors: string[]; // by number of companies
  size: Map<string, number>; // companies per sector
  named: number[][]; // per category the companies that name it
};
export type Line = Category["line"];
export type Meaning = "wording" | "naming" | "line";

export const LINES: [Line, string][] = [
  ["price", "Prices"], ["volume", "Sales volume"], ["costs", "Costs"], ["capex", "Capital spending"], ["wacc", "Interest and cost of capital"], ["tax_rate", "Tax rate"], ["none", "No cash effect"],
];
const LINE_NAMES = new Map(LINES);
export const lineName = (line: Line) => LINE_NAMES.get(line) ?? line;

export const percent = (share: number) => `${Math.round(share * 100)}%`;
export const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${-n}` : "0");
export const number = (n: number, digits = 0) => n.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits }).replace("-", "−");

/** Everyone warns about the share price; it says nothing about how alike two companies are. */
const SAYS_NOTHING = "share";

export function risksOf(overview: Overview): Risks {
  const size = new Map<string, number>();
  const named: number[][] = overview.categories.map(() => []);
  overview.companies.forEach((company, i) => {
    size.set(company.sector, (size.get(company.sector) ?? 0) + 1);
    company.names.forEach((c) => named[c].push(i));
  });
  return { ...overview, size, named, sectors: [...size.keys()].sort((a, b) => size.get(b)! - size.get(a)!), at: new Map(overview.categories.map((c, i) => [c.key, i])) };
}

export const inSector = (risks: Risks, category: number, sector: string) =>
  sector ? risks.named[category].filter((i) => risks.companies[i].sector === sector).length : risks.named[category].length;

/** Share of the companies (of one sector) that name the category. */
export const share = (risks: Risks, category: number, sector = "") => inSector(risks, category, sector) / Math.max(1, sector ? risks.size.get(sector) ?? 0 : risks.companies.length);

export const topSectors = (risks: Risks, category: number) =>
  risks.sectors.map((sector) => ({ sector, share: share(risks, category, sector) })).sort((a, b) => b.share - a.share);

const tells = (risks: Risks, category: number) => risks.categories[category].key !== SAYS_NOTHING;

/** The companies that name the most alike risks. A rare risk in common counts more than one that everyone names. */
export function closest(risks: Risks, to: Company): { company: Company; similarity: number; common: number }[] {
  const weight = risks.named.map((companies, c) => (tells(risks, c) && companies.length ? Math.log(risks.companies.length / companies.length) ** 2 : 0));
  const sum = (names: number[]) => names.reduce((total, c) => total + weight[c], 0);
  const mine = new Set(to.names);
  return risks.companies
    .filter((c) => c.company_id !== to.company_id)
    .map((company) => {
      const both = company.names.filter((c) => mine.has(c));
      return { company, common: both.length, similarity: sum(both) / (Math.sqrt(sum(to.names) * sum(company.names)) || 1) };
    })
    .sort((a, b) => b.similarity - a.similarity);
}

/** Risks that at least half of the ten closest companies name and this one does not. */
export function missing(risks: Risks, company: Company, near: Company[]): { category: number; of: number }[] {
  const mine = new Set(company.names);
  return risks.categories
    .map((_, category) => ({ category, of: near.filter((c) => c.names.includes(category)).length }))
    .filter(({ category, of }) => !mine.has(category) && tells(risks, category) && of > 0 && of * 2 >= near.length)
    .sort((a, b) => b.of - a.of);
}

export const pair = (lower: number[][], i: number, j: number) => (i === j ? 0 : lower[Math.max(i, j)][Math.min(i, j)]);

export type Group = { name: string; members: number[] };

/** The tree of risks cut into `count` groups, in the order of the tree. A group is called after the two risks in it that most companies name. */
export function groupsOf(risks: Risks, similarity: Similarity, count: number): Group[] {
  const leaves = similarity.pairs.length;
  const cut = leaves + similarity.merges.length - (count - 1); // from here on two groups join
  const roots: number[] = [];
  const walk = (node: number) => { if (node < cut) roots.push(node); else similarity.merges[node - leaves].slice(0, 2).forEach(walk); };
  walk(leaves + similarity.merges.length - 1);
  return roots.map((root) => leavesUnder(similarity, root)).map((members) => ({ members, name: called(risks, members) }));
}

export function leavesUnder(similarity: Similarity, node: number): number[] {
  const leaves = similarity.pairs.length;
  if (node < leaves) return [node];
  const [a, b] = similarity.merges[node - leaves];
  return [...leavesUnder(similarity, a), ...leavesUnder(similarity, b)];
}

const called = (risks: Risks, members: number[]) =>
  [...members].sort((a, b) => risks.named[b].length - risks.named[a].length).slice(0, 2).map((i) => risks.categories[i].name).join(" · ");

export const byLine = (risks: Risks): Group[] =>
  LINES.map(([line, name]) => ({ name, members: risks.categories.flatMap((c, i) => (c.line === line ? [i] : [])) })).filter((g) => g.members.length);

/** The strongest links between two risks, the strongest first. */
export const links = (similarity: Similarity, most: number) =>
  similarity.pairs.flatMap((row, a) => row.map((value, b) => ({ value, a, b }))).sort((x, y) => y.value - x.value).slice(0, most);

export const mostSimilar = (similarity: Similarity, to: number) =>
  similarity.pairs.map((_, other) => ({ other, value: pair(similarity.pairs, to, other) })).filter(({ other }) => other !== to).sort((a, b) => b.value - a.value).slice(0, 6);

export const median = (values: number[]) => {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted.length ? (sorted[(sorted.length - 1) >> 1] + sorted[sorted.length >> 1]) / 2 : null;
};

/** How far the counts can be trusted; measured by backend/scripts/risk_mapping_check.py. */
export const SORTED_BY_WORDING = "Sorted by wording, without a language model. In a test, 71% of 393 statements got the category that Claude gave them after reading, so a count can be off.";
