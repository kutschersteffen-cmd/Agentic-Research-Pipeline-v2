import { profileChanged } from "./settingsLogic";
import { linksText } from "./linkTypes";
import { NOT_READ, type FullScope, type RunView, type StageCompany, type ThemeProfile } from "./themeApi";

export type Stage = NonNullable<StageCompany["stopped_at"]>;
export type Outcome = NonNullable<StageCompany["outcome"]>;
type Reason = NonNullable<StageCompany["reason"]>;

/** What the list below the graphic shows: the companies that stopped at a stage, the ones no model read that wait for a person ("held"), or the ratings of one outcome. */
export type Choice = { kind: "stage" | "held"; stage: Stage } | { kind: "outcome"; outcome: Outcome };
const keyOf = (c: Choice) => (c.kind === "outcome" ? `outcome:${c.outcome}` : `${c.kind}:${c.stage}`);
export const same = (a: Choice | null, b: Choice) => !!a && keyOf(a) === keyOf(b);
/** A second click on the same button takes the choice back. */
export const toggled = (a: Choice | null, b: Choice): Choice | null => (same(a, b) ? null : b);

const ORDER: Stage[] = ["filters", "report", "words", "models", "theme"];
const STAGE_NAMES: Record<Stage, string> = { filters: "Filters", report: "Report", words: "Search words", models: "Reranker and NLI", theme: "Theme check" };
export const OUTCOMES: Outcome[] = ["High", "Medium", "Low", "needs_person"];
export const OUTCOME_NAMES: Record<Outcome, string> = { High: "Pure play", Medium: "Significant", Low: "Minor", needs_person: "Needs you" };
export const REASON_NAMES: Record<Reason, string> = {
  region: "Region not chosen", sector: "Sector not chosen", industry_code: "Industry code not chosen", no_report: "No report found",
  no_usable_report: "No usable current report", failed: "Reading failed", not_read_yet: "Not read yet", no_search_word: "No search word in the report",
  no_matching_chunks: "No matching passage in the report", not_found: "Not found by any way", no_similar_meaning: "No passage with a similar meaning", screened_out: "Left out by reranker and NLI", segments: "No reported segment fits", chain: "Not in the supply chain", not_in_theme: "Read, does not fit the theme", link: "Linked in a way you did not choose", not_judged: "Not judged by the run", left_out: "Left out by a person", kept_out: "Not taken up in this review",
};
const REASONS = Object.keys(REASON_NAMES) as Reason[];
const DROPPED: Record<Stage, string> = { filters: "left out", report: "not checked", words: "dropped out", models: "dropped out", theme: "dropped out" };

/** The words after a number: plural, then the one for a single company. */
const WORDS: Record<string, [string, string]> = {
  list: ["companies in the list", "company in the list"], run: ["companies in the run", "company in the run"], pass: ["pass your filters", "passes your filters"],
  report: ["have a usable report", "has a usable report"], read: ["reach the model", "reaches the model"], theme: ["checked against the theme", "checked against the theme"], fit: ["fit or may fit the theme", "fits or may fit the theme"],
};
export const wordsOf = (key: string, n: number) => WORDS[key][n === 1 ? 1 : 0];

/** Where a company that no model read and that waits for a person leaves the graphic: it goes to the person, not on to the next column. */
const HELD_AT: Record<NonNullable<StageCompany["not_read"]>, Stage> = {
  known_only: "report", no_search_word: "words", no_matching_chunks: "words", not_found: "words", no_similar_meaning: "words", screened_out: "models",
};
export const heldAt = (c: StageCompany): Stage | null => (c.outcome === "needs_person" && c.not_read ? HELD_AT[c.not_read] : null);

/** `held`: the companies that leave the graphic here for a person, `heldButton` and `heldReasons` their button; they are in `inside` and in `going`, but not in the next column. */
export type Field = {
  stage: Stage; name: string; inside: StageCompany[]; out: StageCompany[]; held: StageCompany[]; words: string; reasons: [string, number][]; button: string; heldButton: string; heldReasons: [string, number][];
};

/** The ways of a search, in the words of the pages (spec theme-lab-three-pages). */
export const WAY_NAMES: Record<string, string> = {
  words: "search words", code: "industry", meaning: "similar meaning", segments: "reported segments", chain: "supply chain", pages: "Company Page", earlier: "earlier theme results",
};
type Used = Pick<NonNullable<RunView["settings"]>, "search_words" | "can_find" | "must_match" | "code_must_match">;

/** Whether the run searched by more than the search words: its first stage is then called "Search". */
export const usesWays = (used: Used | null | undefined) => !!used && ((used.can_find?.length ?? 0) > 0 || (used.must_match?.length ?? 0) > 0 || !!used.code_must_match);

/** What the settings line says of the search: "search words must match", or, with ways, which must match and which find. */
export function searchClause(used: Used): string {
  const names = (ways: string[]) => ways.map((w) => WAY_NAMES[w]).join(", ");
  const must = [...(used.search_words ? ["words"] : []), ...(used.code_must_match ? ["code"] : []), ...used.must_match];
  return [must.length ? `must match: ${names(must)}` : "", used.can_find.length ? `found by any of: ${names(used.can_find)}` : ""].filter(Boolean).join(", ");
}

/** The fields of the chart: Filters only if the filters left a company out; each has the companies that got that far and the ones that stopped there. */
export function fieldsOf(companies: StageCompany[], listStored: boolean, ways = false): Field[] {
  const filtered = companies.some((c) => c.stopped_at === "filters");
  const screened = companies.some((c) => c.stopped_at === "models" || heldAt(c) === "models");
  return ORDER.filter((s) => (s !== "filters" || filtered) && (s !== "models" || screened)).map((stage) => {
    const before = ORDER.slice(0, ORDER.indexOf(stage));
    const left = (c: StageCompany) => { const at = heldAt(c); return at !== null && before.includes(at); }; // gone to a person at an earlier column
    const inside = companies.filter((c) => (!c.stopped_at || !before.includes(c.stopped_at)) && !left(c));
    const out = inside.filter((c) => c.stopped_at === stage);
    const held = inside.filter((c) => heldAt(c) === stage);
    const key = stage === "filters" ? "list" : stage === "report" ? (filtered ? "pass" : listStored ? "list" : "run") : stage === "words" ? "report" : stage === "models" ? "read" : "theme";
    const reasons = REASONS.map((r): [string, number] => [r, out.filter((c) => c.reason === r).length]).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
    const heldReasons = (Object.keys(NOT_READ) as (keyof typeof NOT_READ)[]).map((r): [string, number] => [NOT_READ[r], held.filter((c) => c.not_read === r).length]).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
    return {
      stage, name: stage === "words" && ways ? "Search" : STAGE_NAMES[stage], inside, out, held, words: wordsOf(key, inside.length), reasons: reasons.map(([r, n]) => [REASON_NAMES[r as Reason], n]),
      button: out.length ? `${out.length.toLocaleString("en-US")} ${DROPPED[stage]}` : "None dropped out", heldButton: `${held.length.toLocaleString("en-US")} not read`, heldReasons,
    };
  });
}

/** "Name: 6" for each reason, the largest first; one reason alone stands without its number. */
export const reasonLines = (f: Field): string[] => (f.reasons.length === 1 ? [f.reasons[0][0]] : f.reasons.map(([name, n]) => `${name}: ${n.toLocaleString("en-US")}`));
/** The same for the companies that go to a person unread: "No matching passage in the report, goes to you". */
export const heldLines = (f: Field): string[] => (f.heldReasons.length === 1 ? [`${f.heldReasons[0][0]}, goes to you`] : f.heldReasons.map(([name, n]) => `${name}: ${n.toLocaleString("en-US")}, goes to you`));

/** The companies with this outcome, the heading of their list included. */
export const withOutcome = (companies: StageCompany[], o: Outcome) => companies.filter((c) => c.outcome === o);

const MAX_DOTS = 1500;
/** How many companies one dot stands for. */
export const dotUnit = (all: number) => Math.max(1, Math.ceil(all / MAX_DOTS));
export const dotsOf = (n: number, unit: number) => Math.ceil(n / unit);
export const keyText = (unit: number) => (unit === 1 ? "One dot is one company." : `One dot is ${unit} companies.`);

export const WIDTH = 240;
export const HEIGHT = 220;
const rnd = (k: number) => { const x = Math.sin(k * 127.1 + 3.7) * 43758.5453; return x - Math.floor(x); };

export type Dot = { x: number; y: number; r: number; go: boolean };

/** One dot per company (or per `unit` of them) in a band that narrows from the left to the right: the ones that go on lie in the middle, the others around them.
 * `all`: dots of the whole run, which sets the height of the band, so that the fields have one scale. */
export function layout(all: number, inside: number, go: number): Dot[] {
  if (inside < 1) return [];
  const band = (n: number) => Math.max(44, 200 * Math.sqrt(n / all));
  const a = band(inside) / 2;
  const b = band(go) / 2 + 2;
  const half = (x: number) => { const t = Math.max(0, Math.min(1, (x / WIDTH - 0.25) / 0.75)); return a + (b - a) * t * t * (3 - 2 * t); };
  let s = Math.sqrt((WIDTH * (a + b)) / inside);
  let points: { x: number; y: number; q: number }[] = [];
  for (let k = 0; k < 200; k++) {
    points = [];
    let column = 0;
    const edge = Math.min(6, s * 0.33) + 1;
    for (let x = s / 2 + 2; x <= WIDTH - edge; x += s * 0.92, column++) {
      const q = half(x);
      const m = Math.max(1, Math.floor((2 * q) / s));
      for (let j = 0; j < m; j++) points.push({ x, y: (j - (m - 1) / 2 + (column % 2 ? 0.22 : -0.22) * (m > 1 ? 1 : 0)) * s, q });
    }
    if (points.length >= inside) break;
    s *= 0.975;
  }
  const cut = new Set(points.map((_, k) => k).sort((x, y) => rnd(x) - rnd(y)).slice(0, Math.max(0, points.length - inside)));
  const r = Math.min(6, s * 0.33);
  return points.filter((_, k) => !cut.has(k))
    .map((p, k) => ({ ...p, rank: Math.round(Math.abs(p.y / p.q) / 0.14) + rnd(k) * 0.9 }))
    .sort((p, q) => p.rank - q.rank)
    .map((p, k) => ({ x: p.x, y: HEIGHT / 2 + p.y, r, go: k < go }));
}

/** The name of the stage a company stands at, for a search over the whole run. */
export const stageLabel = (c: StageCompany) => (c.stopped_at ? STAGE_NAMES[c.stopped_at] : c.outcome === "needs_person" ? "Needs you" : "In the theme");
/** Why it stopped, or what it is. */
export const whyOf = (c: StageCompany) => (heldAt(c) ? `${NOT_READ[c.not_read!]}, goes to you` : c.outcome ? OUTCOME_NAMES[c.outcome] : c.reason ? REASON_NAMES[c.reason] : "");

/** The way of a company through the stages, one line each, and where and why it stopped. */
export function wayOf(c: StageCompany, withFilters: boolean): { steps: string[]; stop: { name: string; detail: string | null } | null } {
  const steps: string[] = [];
  const stop = { name: c.reason ? REASON_NAMES[c.reason] : "", detail: c.detail };
  if (c.stopped_at === "filters") return { steps, stop };
  if (withFilters) steps.push("Passes your filters");
  if (c.stopped_at === "report") return { steps, stop };
  const held = heldAt(c); // no model read it: it goes to a person without the later steps
  if (held !== "report") steps.push("Has a usable report");
  if (c.stopped_at === "words") return { steps, stop };
  if (c.stopped_at === "models") return { steps, stop };
  if (held) return { steps: [...steps, "Needs your decision"], stop: null };
  steps.push("Checked against the theme");
  if (c.stopped_at === "theme") return { steps, stop };
  steps.push(c.outcome === "needs_person" ? "Needs your decision" : `Fits the theme: ${OUTCOME_NAMES[c.outcome!]}`);
  return { steps, stop: null };
}

/** The line under the heading: where the settings come from and what they are. `profile`: null while the profiles are being read (nothing is said about a change yet), undefined if it no longer exists.
 * `wordsMustMatch`: what the newest run used; null before a run. */
export function settingsLine(scope: FullScope, profile: ThemeProfile | undefined | null, wordsMustMatch: boolean | null, used?: Used | null): string {
  const codes = scope.industry_codes.length === 0 && scope.without_code ? "all industry codes" : `industry codes: ${[...scope.industry_codes, ...(scope.without_code ? ["no code"] : [])].join(", ")}`;
  const parts = [
    scope.regions.length ? `regions: ${scope.regions.join(", ")}` : "all regions",
    scope.sectors.length ? `sectors: ${scope.sectors.join(", ")}` : "all sectors",
    codes,
    used && usesWays(used) ? searchClause(used) : wordsMustMatch === false ? "the model reads all reports" : "search words must match",
    `links: ${linksText(scope.links)}`,
  ];
  const head = scope.profile ? (profile === null || (profile && !profileChanged(scope, profile)) ? `Profile “${scope.profile}”:` : `Profile “${scope.profile}” (changed):`) : "Settings:";
  return `${head} ${parts.join(", ")}.`;
}
