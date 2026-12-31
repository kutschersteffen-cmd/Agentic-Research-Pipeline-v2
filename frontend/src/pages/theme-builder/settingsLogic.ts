import type { CompanyScope, FullScope, ThemeCompanies, ThemeProfile, ThemeStudy } from "./themeApi";

type CodeCount = ThemeCompanies["industry_codes"][number];
export type Patch = Partial<CompanyScope>;

/** The values a row of buttons shows: the ones of the index, then saved ones that the index does not have, so that they can be turned off. */
export const withSaved = (options: string[], saved: string[]): string[] => [...options, ...saved.filter((s) => !options.includes(s))];

/** The buttons of a region or sector row that are on: none saved means all. */
export const valuesOn = (all: string[], saved: string[]): string[] => (saved.length ? saved : all);

/** What to save after a click on `value`: the chosen values, an empty list when all are on, or null when it is the last one that is on. */
export function toggledValues(all: string[], saved: string[], value: string): string[] | null {
  const on = valuesOn(all, saved);
  if (on.includes(value) && on.length === 1) return null;
  const next = on.includes(value) ? on.filter((v) => v !== value) : [...on, value];
  return all.every((v) => next.includes(v)) ? [] : all.filter((v) => next.includes(v));
}

/** The codes of the index with their counts, then saved codes it does not have, with the count 0. */
export const codesShown = (counted: CodeCount[], saved: string[]): CodeCount[] =>
  [...counted, ...saved.filter((c) => !counted.some((x) => x.code === c)).map((code) => ({ code, count: 0, title: "" }))];

/** "Manufacture of electrical equipment" -> "Electrical equipment". */
export const shortTitle = (title: string): string => {
  const short = title.replace(/^Manufacture of /, "");
  return short.charAt(0).toUpperCase() + short.slice(1);
};

/** What a click on a code, or on "No code", saves. All on and "No code" on is no filter at all, saved as nothing; null refuses to turn off the last code. */
export function toggledCode(shown: CodeCount[], scope: FullScope, code: string | null): Patch | null {
  const all = shown.map((c) => c.code);
  let withoutCode = scope.without_code;
  let codes = valuesOn(all, scope.industry_codes);
  if (code === null) withoutCode = !withoutCode;
  else {
    const next = toggledValues(all, scope.industry_codes, code);
    if (next === null) return null;
    codes = valuesOn(all, next);
  }
  return codes.length === all.length && withoutCode ? { industry_codes: [], without_code: true } : { industry_codes: codes, without_code: withoutCode };
}

type Settings = Pick<CompanyScope, "regions" | "sectors" | "industry_codes" | "without_code" | "search_words" | "passages" | "reported_revenue" | "company_reading" | "link_types" | "links" | "can_find" | "must_match" | "meaning_top" | "small_models" | "find_in" | "near_words" | "models" | "schema_values" | "whole_report" | "without_report">;
const same = (a: string[] = [], b: string[] = []) => a.length === b.length && [...a].sort().every((v, i) => v === [...b].sort()[i]);

/** Whether the settings of the page are the ones that were saved. */
export const sameSettings = (a: Settings, b: Settings): boolean =>
  same(a.regions, b.regions) && same(a.sectors, b.sectors) && same(a.industry_codes, b.industry_codes) && a.without_code === b.without_code &&
  a.search_words === b.search_words && a.passages === b.passages && a.reported_revenue === b.reported_revenue && a.company_reading === b.company_reading &&
  a.link_types === b.link_types && same(a.links ?? [], b.links ?? []) && (a.links == null) === (b.links == null) &&
  same(a.can_find, b.can_find) && same(a.must_match, b.must_match) && a.meaning_top === b.meaning_top && a.small_models === b.small_models && same(a.find_in, b.find_in) &&
  a.near_words === b.near_words && a.models === b.models && a.schema_values === b.schema_values && a.whole_report === b.whole_report && a.without_report === b.without_report;

export const profileChanged = (scope: FullScope, profile: ThemeProfile | undefined): boolean => !!profile && !sameSettings(scope, profile.settings);

export const studyChanged = (scope: FullScope, study: ThemeStudy | undefined): boolean =>
  !!study && (scope.source_id !== study.source_id || !same(scope.check_anyway, study.check_anyway) || !sameSettings(scope, study.settings));
