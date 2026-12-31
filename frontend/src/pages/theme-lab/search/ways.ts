import type { CompanyScope } from "../../theme-builder/themeApi";
import type { ScopeChange, ScopeNow } from "../useScope";

/** The five ways that find a company, in the order of the rows of stage 3. */
export const WAYS = ["words", "meaning", "code", "segments", "chain"] as const;
export type Way = (typeof WAYS)[number];
export type Level = "off" | "include" | "require";
export type Search = "narrow" | "wide" | "every";

export const WAY_NAMES: Record<Way, string> = { words: "Search words", meaning: "Similar meaning", code: "Industry", segments: "Reported segments", chain: "Supply chain" };
export const LEVEL_NAMES: [Level, string][] = [["off", "Off"], ["include", "Include"], ["require", "Require"]];

/** What the settings say about one way. "Require" is `Must match`, "Include" is `Can find` of the spec of the wide search. Words and code have settings of their own. */
export function levelOf(scope: ScopeNow, way: Way): Level {
  if (way === "words") return scope.search_words ? "require" : scope.can_find.includes("words") ? "include" : "off";
  if (way === "code") return scope.industry_codes.length === 0 ? "off" : scope.can_find.includes("code") ? "include" : "require";
  return (scope.must_match as string[]).includes(way) ? "require" : scope.can_find.includes(way) ? "include" : "off";
}

/** The order the server keeps the ways in. */
const SERVER_ORDER: Way[] = ["words", "code", "meaning", "segments", "chain"];
const without = <T extends string>(list: T[], way: string): T[] => list.filter((w) => w !== way);

/** What to save when `way` is set to `level`. `allCodes` are the divisions of the index: "Include" and "Require" for the industry need at least one, and the page saves them all.
 * "Include" and "Require" for the industry are the one setting that already holds codes, so the codes the analyst chose stay. */
export function setLevel(scope: ScopeNow, way: Way, level: Level, allCodes: string[]): ScopeChange {
  const found = without(scope.can_find, way);
  const include = level === "include" ? SERVER_ORDER.filter((w) => w === way || found.includes(w)) : found;
  if (way === "words") return { search_words: level === "require", can_find: include };
  if (way === "code") {
    if (level === "off") return { industry_codes: [], without_code: true, can_find: found };
    return { industry_codes: scope.industry_codes.length ? scope.industry_codes : allCodes, can_find: include };
  }
  const required = level === "require" ? [...scope.must_match, way] : without(scope.must_match as string[], way);
  return { must_match: required as CompanyScope["must_match"], can_find: include };
}

/** The settings of stage 3 that each of the three searches saves; everything else stays. `allCodes` is not needed: all three leave the industry off. */
export const PRESETS: Record<Search, ScopeChange> = {
  narrow: { search_words: true, can_find: [], must_match: [], industry_codes: [], without_code: true, find_in: ["segments", "pages", "earlier"], near_words: true },
  wide: { search_words: false, can_find: ["words", "meaning", "segments", "chain"], must_match: [], industry_codes: [], without_code: true, meaning_top: 50, find_in: ["segments", "pages", "earlier"], near_words: true },
  every: { search_words: false, can_find: [], must_match: [], industry_codes: [], without_code: true, find_in: ["segments", "pages", "earlier"], near_words: true },
};

/** The line that tells what the choices of stage 3 mean together. */
export function choiceLine(scope: ScopeNow): string {
  const names = (level: Level) => WAYS.filter((w) => levelOf(scope, w) === level).map((w) => WAY_NAMES[w].toLowerCase());
  const [needs, any] = [names("require"), names("include")];
  if (needs.length === 0 && any.length === 0) return "The model reads every report.";
  if (needs.length === 0) return `One hit is enough: ${any.join(", ")}.`;
  const base = `A company needs: ${needs.join(" and ")}.`;
  return any.length ? `${base} “Include” has no effect beside “Require”.` : base;
}
