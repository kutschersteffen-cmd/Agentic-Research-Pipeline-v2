/** What a page filters by. The address holds the filters under the names of the API, so a reload and a shared link show the same. */

export const FILTER_KEYS = [
  "year", "month", "fund", "legal_entity", "company", "category", "pillar", "proponent", "country", "region", "sector", "meeting_type", "vote",
  "topic", "area", "guideline",
] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];

export type Filters = Partial<Record<FilterKey | "source", string[]>> & { against_only?: boolean; q?: string };

export function filtersOf(params: URLSearchParams): Filters {
  const filters: Filters = {};
  for (const key of [...FILTER_KEYS, "source"] as const) if (params.has(key)) filters[key] = params.getAll(key).filter(Boolean);
  if (params.get("against_only") === "true") filters.against_only = true;
  if (params.get("q")) filters.q = params.get("q")!;
  return filters;
}

/** The address with these filters in place of the ones it has; everything else in it stays. */
export function withFilters(params: URLSearchParams, filters: Filters): URLSearchParams {
  const next = new URLSearchParams(params);
  for (const key of [...FILTER_KEYS, "source", "against_only", "q"]) next.delete(key);
  for (const key of [...FILTER_KEYS, "source"] as const) for (const value of filters[key] ?? []) next.append(key, value);
  if (filters.against_only) next.set("against_only", "true");
  if (filters.q) next.set("q", filters.q);
  return next;
}

/** The filters as query parameters of `GET /votes` and the routes below it. */
export function queryOf(filters: Filters) {
  const { year, month, ...rest } = filters;
  return { ...rest, year: year?.map(Number), month: month?.map(Number) };
}

/** Filters with a control of their own on the page, which clearing the others leaves as they are. */
export const BESIDE_CHIPS: string[] = ["year", "fund", "legal_entity"];
export const cleared = ({ year, fund, legal_entity, source }: Filters): Filters => ({ year, fund, legal_entity, source });

/** Both filters at once: the page's and the ones stored with a widget. Where both name values for one key, only the shared ones pass. */
export function both(page: Filters, widget: Filters): Filters {
  const out: Filters = { ...page, against_only: page.against_only || widget.against_only };
  for (const key of [...FILTER_KEYS, "source"] as const) {
    const [a, b] = [page[key], widget[key]];
    if (!b?.length) continue;
    const shared = a?.length ? a.filter((v) => b.includes(v)) : b;
    out[key] = shared.length ? shared : ["\u0000"]; // no value passes
  }
  return out;
}
