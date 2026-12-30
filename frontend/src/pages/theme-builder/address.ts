/** The pages of a theme in Theme Lab, in order: Theme Machine, Companies, Search & Results. */
export const PAGES = [["machine", "Theme Machine"], ["companies", "Companies"], ["search", "Search & Results"]] as const;
export type Page = (typeof PAGES)[number][0];
/** The tabs of Search & Results, in order. `search` is the first. */
export const TAB_IDS = ["search", "run", "review", "result", "changes", "delivery"] as const;
export type TabId = (typeof TAB_IDS)[number];
/** The title of a theme's page. */
export const screenTitle = (screen: Page | "overview"): string => PAGES.find(([id]) => id === screen)?.[1] ?? "Overview";

export type ThemeRef = { taxonomyId: string; version: number };
/** Where a theme graph starts: from the list of graphs, from the form, or from a graph that is extended or gets a new version. */
export type GraphStart = "choose" | "new" | "extend" | "version";

export type MachineAddress = { screen: "machine"; theme: ThemeRef | null; from?: GraphStart; signal?: string };
export type CompaniesAddress = { screen: "companies"; theme: ThemeRef | null };
/** `tab` null: the page opens the tab the theme waits on. */
export type SearchAddress = { screen: "search"; theme: ThemeRef | null; tab: TabId | null };
export type StepAddress = MachineAddress | CompaniesAddress | SearchAddress;
/** A theme without its version, or a run: the page finds the version and goes there. */
export type LookupAddress = { screen: "find"; theme: string } | { screen: "find"; run: string };
/** `overview`: the old page of one theme, which leads to the page the theme waits on. `redirect`: an old address that has a new one. */
export type Address = { screen: "start" } | { screen: "overview"; theme: ThemeRef | null } | { screen: "redirect"; to: string } | LookupAddress | StepAddress;

const isPage = (s: string | undefined): s is Page => PAGES.some(([id]) => id === s);
const isTab = (s: string | undefined): s is TabId => TAB_IDS.some((id) => id === s);
const isStart = (s: string | undefined): s is GraphStart => s === "new" || s === "extend" || s === "version";

const themeOf = (id: string | undefined, version: string | undefined): ThemeRef | null => (id && Number(version) > 0 ? { taxonomyId: id, version: Number(version) } : null);
const at = (theme: ThemeRef | null) => (theme ? `/${encodeURIComponent(theme.taxonomyId)}/${theme.version}` : "");

/** `/rdLab` is the Overview of all themes; `/rdLab/machine/<theme>/<version>`, `/rdLab/companies/<theme>/<version>` and `/rdLab/search/<theme>/<version>/<tab>` the three pages of a theme.
 * The ways into a new graph are `/rdLab/machine`, `/rdLab/machine/new`, `/rdLab/machine/extend/<theme>/<version>` and `/rdLab/machine/version/<theme>/<version>`; `signal` is the radar
 * signal a new theme starts from. `/rdLab/theme/<theme>` and `/rdLab/run/<run>` lead to the theme's page. The addresses from before (`graph`, `activities`, `schema`, `results`, `overview`) lead to the new ones.
 * Any other address is the Overview. */
export function parseAddress(pathname: string, search: string): Address {
  const [, , page, ...rest] = pathname.split("/").map(decodeURIComponent);
  if (page === "theme" && rest[0]) return { screen: "find", theme: rest[0] };
  if (page === "run" && rest[0]) return { screen: "find", run: rest[0] };
  if (page === "overview") return { screen: "overview", theme: themeOf(rest[0], rest[1]) };
  if (page === "graph") return { screen: "redirect", to: `/rdLab/machine${rest.map((x) => `/${encodeURIComponent(x)}`).join("")}${search}` };
  if (page === "activities" || page === "schema") return { screen: "redirect", to: `/rdLab/machine${at(themeOf(rest[0], rest[1]))}` };
  if (page === "results") return { screen: "redirect", to: `/rdLab/search${at(themeOf(rest[0], rest[1]))}/result` };
  if (!isPage(page)) return { screen: "start" };
  if (page === "companies") return { screen: "companies", theme: themeOf(rest[0], rest[1]) };
  if (page === "search") return { screen: "search", theme: themeOf(rest[0], rest[1]), tab: isTab(rest[2]) ? rest[2] : null };
  const from = isStart(rest[0]) ? rest[0] : undefined;
  const theme = from ? themeOf(rest[1], rest[2]) : themeOf(rest[0], rest[1]);
  if (theme && !from) return { screen: "machine", theme };
  return { screen: "machine", theme, from: from && (from === "new" || theme) ? from : "choose", signal: new URLSearchParams(search).get("signal") ?? undefined };
}

export const machineHref = (theme: ThemeRef | null) => `#/rdLab/machine${at(theme)}`;
export const companiesHref = (theme: ThemeRef | null) => `#/rdLab/companies${at(theme)}`;
/** A tab of Search & Results; without one the page opens the tab the theme waits on. */
export const searchHref = (theme: ThemeRef | null, tab?: TabId) => `#/rdLab/search${at(theme)}${tab ? `/${tab}` : ""}`;

export function graphHref(from: GraphStart, { theme, signal }: { theme?: ThemeRef; signal?: string } = {}) {
  return `#/rdLab/machine${from === "choose" ? "" : `/${from}`}${theme ? at(theme) : ""}${signal ? `?signal=${encodeURIComponent(signal)}` : ""}`;
}

export const go = (href: string) => { window.location.hash = href; };
