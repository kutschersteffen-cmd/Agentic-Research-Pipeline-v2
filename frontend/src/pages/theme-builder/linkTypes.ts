import type { CompanyRating, CompanyScope } from "./themeApi";

/** The types of link in the order of the table in the spec; a list of links is always kept in this order. */
export const LINK_TYPES = ["makes", "supplies", "uses", "holds", "develops"] as const;
export type LinkType = (typeof LINK_TYPES)[number];
export const LINK_NAMES: Record<LinkType, string> = { makes: "Makes it", supplies: "Supplies parts", uses: "Runs it", holds: "Holds a stake or is a partner", develops: "Develops it" };

export const AS_THEME_SAYS = "As the theme says";
export const linkName = (type: string): string => LINK_NAMES[type as LinkType] ?? type;

/** The names of the links of a company, each once, in the order the run gave them. */
export const linkNames = (links: { type: string }[]): string[] => [...new Set(links.map((l) => linkName(l.type)))];

/** The setting of the line under the stages: "Makes it, Supplies parts" or "as the theme says". */
export const linksText = (links: CompanyScope["links"]): string => (links?.length ? links.map(linkName).join(", ") : "as the theme says");

/** What a click on a type saves. `"theme"` is "As the theme says". Null: nothing changes (it is on already, or it is the last type that is on). */
export function clickedLink(chosen: CompanyScope["links"], click: LinkType | "theme"): { links: LinkType[] | null } | null {
  const on: LinkType[] = chosen ?? [];
  if (click === "theme") return chosen === null || chosen === undefined ? null : { links: null };
  if (!on.includes(click)) return { links: LINK_TYPES.filter((t) => t === click || on.includes(t)) };
  return on.length === 1 ? null : { links: on.filter((t) => t !== click) };
}

/** What the choice would leave out, counted at once from the ratings of the last run: those with links, none of them chosen, without a decision and without a correction. */
export function leftOutByLinks(ratings: CompanyRating[] | undefined, chosen: CompanyScope["links"]): string {
  if (!chosen?.length) return "–";
  if (!ratings?.some((r) => r.links != null)) return "Known after a run";
  const out = ratings.filter((r) => r.links?.length && !r.links.some((l) => (chosen as string[]).includes(l.type)) && !r.decision && !r.correction);
  return `${out.length} in the last run`;
}
