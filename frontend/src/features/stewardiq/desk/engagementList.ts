import { dayMonth } from "../../../lib/issuer360.ts";
import type { S } from "../../../types";

/** What the Companies page of the Engagement Desk (spec engagement-desk, slice 1) says about the list of a year. Nothing here reads or draws. */

export type List = S["EngagementListOut"];
export type Listed = S["ListedCompany"];
export type ThemeId = S["AddCompany"]["themes"][number];
type HistoryItem = S["HistoryItem"];
type ListCheck = S["ListCheck"];
type FileChange = S["FileChange"];
type ListItem = S["ListItem"];

/** The shipped names. */
export const THEMES: Record<ThemeId, string> = {
  corporate_governance: "Corporate Governance", nature: "Nature", transition: "Transition", ai: "AI",
  supply_chain_human_rights: "Supply Chain & Human Rights", norm_violations: "Norm Violations", financial_matters: "Financial Matters", individual: "Individual",
};
export const THEME_IDS = Object.keys(THEMES) as ThemeId[];
/** The names of the themes today; a person can change them (`useThemeNames`). */
export type ThemeNames = Record<ThemeId, string>;
export const themeName = (id: string, names: ThemeNames = THEMES): string => names[id as ThemeId] ?? id;
/** The themes of a company; `Individual` is named by its own text. */
export const themesText = (c: Pick<Listed, "themes" | "individual_theme">, names: ThemeNames = THEMES): string =>
  c.themes.map((id) => (id === "individual" && c.individual_theme ? c.individual_theme : themeName(id, names))).join(", ");

export const STAGES = ["Goal set", "Contacted", "Acknowledged", "Promised", "Delivered"];
export const NOT_STARTED = "Not started";
const NO_VALUE = "none"; // how the file route names an empty field

const thisYear = (): number => new Date().getUTCFullYear();
export const isPastYear = (year: number): boolean => year < thisYear();
/** The year of the address, else the current one. */
export const yearOf = (asked: string | null): number => (/^20\d\d$/.test(asked ?? "") ? Number(asked) : thisYear());
/** Every year with a list, the current one, the next and the one that is open; the newest first. */
export const yearsToPick = (stored: number[], open: number): number[] =>
  [...new Set([...stored, open, thisYear(), thisYear() + 1])].sort((a, b) => b - a);

const KINDS: Record<string, string> = {
  call: "call", meeting: "meeting", letter: "letter answered", email: "e-mail", shareholder_meeting: "shareholder meeting",
};
const withoutYear = (iso: string): string => dayMonth(iso).replace(/ \d{4}$/, "");
const counted = (n: number, one: string): string => `${n} ${n === 1 ? one : `${one}s`}`;

/** What stands under `Engaged in <year>`. */
export function engagedText(c: Listed, year: number): string {
  if (c.state === "written") return "Written, no reply";
  if (c.state === "none") return isPastYear(year) ? "Not engaged" : "Not yet";
  if (isPastYear(year)) return counted(c.contacts[year] ?? 0, "contact");
  return `${withoutYear(c.engaged_on!)}, ${KINDS[c.engaged_kind ?? ""] ?? "contact"}`;
}

const RESULTS: Record<NonNullable<Listed["result"]>, string> = {
  reached: "Goal reached", partly: "Partly reached", not_reached: "Not reached", still_open: "Goal, still open", information: "Information talk", no_goal: "No goal",
};
export const resultText = (c: Listed): string => (c.result ? RESULTS[c.result] : "—");

/** Millions of euros: whole ones, and one decimal below ten. */
export const millions = (eur: number): string => {
  const m = eur / 1e6;
  return m.toLocaleString("en", { maximumFractionDigits: m < 10 ? 1 : 0 });
};
/** Tonnes as `38 kt`, below a thousand as `640 t`. */
export const emissions = (tonnes: number): string =>
  tonnes >= 1000 ? `${(tonnes / 1000).toLocaleString("en", { maximumFractionDigits: tonnes < 10_000 ? 1 : 0 })} kt` : `${Math.round(tonnes)} t`;

export type Filters = Partial<Record<"theme" | "lead" | "stage" | "sector" | "region", string>>;
export type State = "all" | "engaged" | "open";
const VALUES: Record<keyof Filters, (c: Listed) => string[]> = {
  theme: (c) => c.themes, lead: (c) => (c.lead ? [c.lead] : []), stage: (c) => [c.stage ?? NO_VALUE],
  sector: (c) => (c.sector ? [c.sector] : []), region: (c) => (c.region ? [c.region] : []),
};
const FIELDS = Object.keys(VALUES) as (keyof Filters)[];
const isEngaged = (c: Listed): boolean => c.state === "engaged";

export const shownCompanies = (companies: Listed[], filters: Filters, state: State): Listed[] =>
  companies.filter((c) => (state === "all" || isEngaged(c) === (state === "engaged")) && FIELDS.every((f) => !filters[f] || VALUES[f](c).includes(filters[f])));

/** The values a filter offers: those of the companies, in a fixed order for themes and stages. */
export function filterOptions(companies: Listed[], field: keyof Filters, names: ThemeNames = THEMES): { value: string; label: string }[] {
  const there = new Set(companies.flatMap(VALUES[field]));
  if (field === "theme") return THEME_IDS.filter((id) => there.has(id)).map((id) => ({ value: id, label: names[id] }));
  if (field === "stage") return [NO_VALUE, ...STAGES].filter((s) => there.has(s)).map((s) => ({ value: s, label: s === NO_VALUE ? NOT_STARTED : s }));
  return [...there].sort((a, b) => a.localeCompare(b)).map((value) => ({ value, label: value }));
}

/** The query of the file with the rows the page shows. */
export function fileQuery(filters: Filters, state: State, scope: "list" | "held"): string {
  const query = new URLSearchParams({ scope });
  for (const field of FIELDS) if (filters[field]) query.set(field, filters[field]);
  for (const s of state === "engaged" ? ["engaged"] : state === "open" ? ["written", "none"] : []) query.append("state", s);
  return query.toString();
}

export const engagedCount = (companies: Listed[]): number => companies.filter(isEngaged).length;

/** What one change of the list did. */
export function historyText({ action, before, after, also }: HistoryItem, names: ThemeNames = THEMES): string {
  const asText = (v: HistoryItem["before"]): string => (Array.isArray(v) ? v.map((id) => themeName(id, names)).join(", ") : v) || "none";
  const lead = also.lead ? ` Lead: ${also.lead[1] ?? "none"}.` : "";
  if (action === "added") return `Added with ${asText(after)}.${lead}`;
  if (action === "removed") return "Taken off the list.";
  if (action === "lead") return `Lead changed from ${asText(before)} to ${asText(after)}.`;
  if (action === "not_engaged") return "Reason for no engagement set.";
  return asText(before) === asText(after) ? `Text of Individual: ${also.individual_theme?.[1] ?? "none"}.${lead}` : `Themes changed from ${asText(before)} to ${asText(after)}.${lead}`;
}

export type ThemesForm = { themes: ThemeId[]; individual_theme: string; reason: string };
/** At least one theme, a reason, and a text of its own for `Individual`. */
export const isComplete = (f: ThemesForm): boolean => f.themes.length > 0 && !!f.reason.trim() && (!f.themes.includes("individual") || !!f.individual_theme.trim());

const TAKE_FILE = ["Use file", "Add"];
const NO_TEXT = ["Individual (no text)", "No theme"]; // details that are no word of the file

/** The company's item with the theme a person chose for a word the file could not be read with. */
function withTheme(item: ListItem, change: FileChange, theme: ThemeId): ListItem {
  const word = theme === "individual" && !NO_TEXT.includes(change.detail) ? change.detail : null;
  const texts = [item.individual_theme, word].filter(Boolean);
  return { ...item, themes: [...new Set([...item.themes, theme])], individual_theme: texts.join("; ") || null };
}

/** What `Save list` sends: the file as checked, with the choices a person made (`choices[i]` belongs to `changes[i]`). */
export function loadBody(check: ListCheck, choices: string[], fileName: string, names: ThemeNames = THEMES): S["LoadList"] {
  const items = new Map(check.entries.map((e) => [e.company_uuid, e]));
  const removed: string[] = [];
  const leftOut = new Set<string>();
  const cases = check.changes.map((change, i) => ({ change, choice: choices[i] }));
  for (const { change, choice } of cases) {
    if (!change.company_uuid) continue;
    if (choice === "Take off") removed.push(change.company_uuid);
    if (choice === "Leave out") leftOut.add(change.company_uuid);
    if (TAKE_FILE.includes(choice) && change.entry) items.set(change.company_uuid, change.entry);
  }
  for (const { change, choice } of cases) {
    const item = change.company_uuid && (items.get(change.company_uuid) ?? change.entry);
    const theme = change.change === "Unknown theme" && THEME_IDS.find((id) => names[id] === choice); // none for `Ignore`
    if (theme && item && !leftOut.has(item.company_uuid)) items.set(item.company_uuid, withTheme(item, change, theme));
  }
  // A company without any theme cannot be on the list.
  const entries = [...items.values()].filter((e) => e.themes.length > 0) as S["LoadItem"][];
  return { entries, removed, file_name: fileName, version: check.version };
}
