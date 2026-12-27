import type { S } from "../../../types";

export type LedgerTab = S["LedgerOut"]["tab"];

export const ledgerHref = (id: string): string => `#/companies/${encodeURIComponent(id)}`;

const grouped = (n: number): string => n.toLocaleString("en-US", { maximumFractionDigits: 2 });

const CURRENCY = "[A-Z]{3}|[€$£]";
const SCALE = "[Mm]illions?|[Bb]illions?|m|bn";
/** `USD million`, `€m`, `in €m`, `million €`, and `in millions`, which names no currency. */
const MONEY = [new RegExp(`^(?:in )?(?<currency>${CURRENCY}) ?(?:in )?(?<scale>${SCALE})$`), new RegExp(`^(?:in )?(?<scale>[Mm]illions?|[Bb]illions?)(?: (?<currency>${CURRENCY}))?$`)];
const CODE: Record<string, string> = { "€": "EUR", "£": "GBP" }; // a bare $ may be any dollar, so it stays

/** The currency of an amount (empty when its unit names none) and how many millions one of its units is (`EUR billion` is 1,000), or null for any other unit. */
function money(unit: string | null): { currency: string; millions: number } | null {
  const hit = MONEY.map((re) => re.exec(unit ?? "")?.groups).find(Boolean);
  if (!hit) return null;
  const currency = hit.currency ?? "";
  return { currency: CODE[currency] ?? currency, millions: /^b/i.test(hit.scale) ? 1000 : 1 };
}

/** The currency an amount's unit names; empty when it names none. */
export const currencyOf = (unit: string | null): string => money(unit)?.currency ?? "";

/** Whether amounts shown side by side (a table row, a column) read in billions: when the largest is a billion or more. */
export const inBillions = (values: unknown[], unit: string | null): boolean => {
  const m = money(unit);
  return !!m && values.some((v) => typeof v === "number" && Math.abs(v) * m.millions >= 1000);
};

/** One decimal from 10 billion, two below; an amount too small for that keeps its first two digits, so it never reads 0.00. */
function billionsText(n: number): string {
  const size = Math.abs(n);
  if (size > 0 && size < 0.1) return n.toLocaleString("en-US", { maximumSignificantDigits: 2 });
  const digits = size >= 10 ? 1 : 2;
  return n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** A number with its unit, e.g. `716.9 USD bn` or `512 USD m`; a text value as it is. `billions` makes an amount follow its neighbours. */
export function valueText(value: unknown, unit: string | null, billions = inBillions([value], unit)): string {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value !== "number") return String(value);
  const m = money(unit);
  if (!m) return [grouped(value), unit].filter(Boolean).join(" ");
  const inMillions = value * m.millions;
  return [billions ? billionsText(inMillions / 1000) : grouped(inMillions), m.currency, billions ? "bn" : "m"].filter(Boolean).join(" ");
}

/** An amount the API sends as text (`9576 EUR million`) in the same form; any other text as it is. */
export function shownAmount(shown: string): string {
  const [, value, unit] = /^(-?[\d.,]+) (.+)$/.exec(shown) ?? [];
  const n = Number(value?.replace(/,/g, ""));
  return unit && money(unit) && Number.isFinite(n) ? valueText(n, unit) : shown;
}

/** The amount as it is stored, for the tooltip of a shortened one. */
export const storedText = (value: unknown, unit: string | null): string | undefined =>
  typeof value === "number" && money(unit) ? `${value.toLocaleString("en-US", { maximumFractionDigits: 20 })} ${unit}` : undefined;

export const pctText = (p: number): string => `${p.toFixed(1)}%`;

/** A theme exposure's share (a fraction): `20–45 %` for a range, `34 %` for a point, `—` for none (spec ontology-context). */
export function exposureShareText(r: Pick<S["ExposureRow"], "share" | "share_low" | "share_high">): string {
  const whole = (f: number) => Math.round(f * 100);
  if (r.share_low != null && r.share_high != null) return `${whole(r.share_low)}–${whole(r.share_high)} %`;
  return r.share != null ? `${whole(r.share)} %` : "—";
}

export const sourceCountText = (n: number): string => (n === 0 ? "—" : `${n} ${n === 1 ? "source" : "sources"}`);

/** `10-K FY2025`; the year is left out when the filing has none. An uploaded annual report is stored as a 10-K too, so only one from the SEC is called that. */
export const filingText = (f: S["Filing"]): string => [f.doc_type === "10-K" && !/^https?:\/\/[^/]*\bsec\./i.test(f.source_url ?? "") ? "Annual report" : f.doc_type, f.fiscal_year != null && `FY${f.fiscal_year}`].filter(Boolean).join(" ");

/** The URL when it is http(s), else null: a stored `javascript:` link must not become a href. */
export const webUrl = (u: string | null | undefined): string | null => (u && /^https?:\/\//i.test(u) ? u : null);

/** The unit of a segment that names none: provider rows. */
export const SEGMENT_UNIT = "USD million";

/** The segment axes in the order they are shown; an extracted breakdown is `segment`, a provider's `operating_segment`. */
export const AXIS_LABEL: Record<string, string> = {
  segment: "By segment", operating_segment: "By segment", geography: "By region", product_company: "By product line", product_standard: "Products and services",
};

/** A company's breakdowns in the order of `AXIS_LABEL`, any other after them. */
export function orderedAxes<T extends { axis: string }>(axes: T[]): T[] {
  const place = (a: T) => { const i = Object.keys(AXIS_LABEL).indexOf(a.axis); return i < 0 ? Infinity : i; };
  return [...axes].sort((a, b) => (place(a) === place(b) ? 0 : place(a) - place(b)));
}

const REGION_CODES = new Set(["EMEA", "APAC", "LATAM", "ASEAN"]);

/** A segment's name as a filing tags it, made readable: the region `UNITED STATES` as `United States`, `North America Segment` without
 * its last word. Capitals stay in every other breakdown, where they are often an abbreviation. */
export function segmentName(name: string, axis: string): string {
  if (name === "Non-US") return "Rest of the world";
  const words = name.replace(/ Segment$/, "");
  const shouted = axis === "geography" && words.length > 3 && words === words.toUpperCase() && !REGION_CODES.has(words);
  return shouted ? words.toLowerCase().replace(/\b[a-z]/g, (c) => c.toUpperCase()) : words;
}

const RELATION_OUT: Record<string, string> = { supplier_of: "Supplies", parent_of: "Parent of", ppa_supplier_of: "PPA supplier of" };
const RELATION_IN: Record<string, string> = { supplier_of: "Supplied by", parent_of: "Subsidiary of", ppa_supplier_of: "PPA customer of" };
export const relationText = (kind: string, dir: "out" | "in"): string => (dir === "out" ? RELATION_OUT : RELATION_IN)[kind] ?? kind.replace(/_/g, " ");

/** The name of the company's GICS class, else of its NACE class. */
export function industryOf(content: Partial<S["ActivitiesContent"]> | undefined): string | undefined {
  const titled = content?.classifications?.filter((c) => c.title) ?? [];
  return (titled.find((c) => c.scheme === "GICS") ?? titled.find((c) => c.scheme.startsWith("NACE")))?.title ?? undefined;
}

const THEME_NAME: Record<string, string> = { cyber: "Cyber security", geopolitical: "Geopolitics" };
/** `supply_chain` as `Supply chain`. */
const themeText = (theme: string) => THEME_NAME[theme] ?? theme.charAt(0).toUpperCase() + theme.slice(1).replace(/_/g, " ");

/** Risk factors by theme, the theme with the most first. */
export function risksByTheme<T extends { theme: string }>(risks: T[]): [theme: string, risks: T[]][] {
  const groups = new Map<string, T[]>();
  for (const r of risks) groups.set(themeText(r.theme), [...(groups.get(themeText(r.theme)) ?? []), r]);
  return [...groups].sort((a, b) => b[1].length - a[1].length);
}

export const weightText = (pct: number | null | undefined): string => (pct != null ? `${pct.toFixed(2)}%` : "—");

/** A number of shares, in billions or millions. */
export const sharesText = (n: number): string => (Math.abs(n) >= 1e9 ? `${(n / 1e9).toFixed(2)} bn` : `${(n / 1e6).toFixed(1)} m`);
