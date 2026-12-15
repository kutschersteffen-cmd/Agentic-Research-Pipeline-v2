import type { components } from "../../api/schema.gen";

// The Portfolios list (spec research-workbench, slice 4): tags, scopes, filters and groupings as plain functions.

export type PortfolioRef = components["schemas"]["Portfolio"];
export type PortfolioGroup = components["schemas"]["PortfolioGroup"];
export type PortfolioAlert = components["schemas"]["Alert"];

export type Scope = "mine" | "team" | "all";
export type GroupBy = "none" | "strategy" | "client" | "groups";

/** The names of the two portfolio groups the scope segment reads. */
export const SCOPE_GROUP: Record<Exclude<Scope, "all">, string> = { mine: "My portfolios", team: "My team" };
export const SCOPE_LABEL: Record<Scope, string> = { mine: "My portfolios", team: "My team", all: "All portfolios" };

/** The value of a `<key>:` tag, "" when the portfolio has none. */
const tagValue = (p: PortfolioRef, key: string): string => (p.tags ?? []).find((t) => t.startsWith(`${key}:`))?.slice(key.length + 1) ?? "";
export const strategyOf = (p: PortfolioRef) => tagValue(p, "mandate");
export const clientOf = (p: PortfolioRef) => tagValue(p, "client");

/** The members of the portfolio group a scope names; a missing group has none. */
export function scopeMembers(groups: readonly PortfolioGroup[], scope: Exclude<Scope, "all">): string[] {
  return groups.find((g) => g.kind === "portfolios" && g.name === SCOPE_GROUP[scope])?.members ?? [];
}

/** The saved portfolio groups that are not one of the two scope groups. */
export const savedGroups = (groups: readonly PortfolioGroup[]): PortfolioGroup[] =>
  groups.filter((g) => g.kind === "portfolios" && g.group_id && !Object.values(SCOPE_GROUP).includes(g.name));

/** Open alerts per portfolio id: every alert not yet closed. */
export function liveAlertCounts(alerts: readonly PortfolioAlert[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const a of alerts) {
    if (!a.portfolio_id || a.status === "resolved" || a.status === "false_positive") continue;
    counts.set(a.portfolio_id, (counts.get(a.portfolio_id) ?? 0) + 1);
  }
  return counts;
}

export type Filters = { strategy: string | null; client: string | null };

/** The distinct non-empty values of a tag, sorted. */
export const distinct = (values: string[]): string[] => [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b));

export function applyFilters(rows: readonly PortfolioRef[], f: Filters): PortfolioRef[] {
  return rows.filter((p) => (f.strategy === null || strategyOf(p) === f.strategy) && (f.client === null || clientOf(p) === f.client));
}

/** Case-insensitive substring match on the name. */
export function matchName(rows: readonly PortfolioRef[], q: string): PortfolioRef[] {
  const needle = q.trim().toLowerCase();
  return needle ? rows.filter((p) => p.name.toLowerCase().includes(needle)) : [...rows];
}

export type Section = { label: string; rows: PortfolioRef[] };

/** The rows in sections: one unnamed section for None; else one per value (or saved group), "—" for the rest. */
export function sections(rows: readonly PortfolioRef[], by: GroupBy, groups: readonly PortfolioGroup[]): Section[] {
  if (by === "none") return [{ label: "", rows: [...rows] }];
  const out = new Map<string, PortfolioRef[]>();
  const put = (label: string, p: PortfolioRef) => out.set(label, [...(out.get(label) ?? []), p]);
  for (const p of rows) {
    if (by === "groups") {
      const own = savedGroups(groups).filter((g) => g.members?.includes(p.portfolio_id));
      if (own.length === 0) put("Not in a group", p);
      for (const g of own) put(g.name, p);
    } else put((by === "strategy" ? strategyOf(p) : clientOf(p)) || "—", p);
  }
  const last = (label: string) => label === "—" || label === "Not in a group";
  return [...out].map(([label, r]) => ({ label, rows: r })).sort((a, b) => Number(last(a.label)) - Number(last(b.label)) || a.label.localeCompare(b.label));
}
