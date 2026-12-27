/** The five steps of the Theme Builder, in order. */
export const STEPS = [["graph", "Theme Graph"], ["activities", "Activities"], ["schema", "Schema"], ["companies", "Companies"], ["results", "Results"]] as const;
export type Step = (typeof STEPS)[number][0];
/** The title of a theme's page. */
export const screenTitle = (screen: Step | "overview"): string => STEPS.find(([id]) => id === screen)?.[1] ?? "Overview";

export type ThemeRef = { taxonomyId: string; version: number };
/** Where a theme graph starts: from the list of graphs, from the form, or from a graph that is extended or gets a new version. */
export type GraphStart = "choose" | "new" | "extend" | "version";

export type StepAddress = { screen: Step; theme: ThemeRef | null; from?: GraphStart; signal?: string };
/** A theme without its version, or a run: the page finds the version and goes there. */
export type LookupAddress = { screen: "find"; theme: string } | { screen: "find"; run: string };
export type Address = { screen: "start" } | { screen: "overview"; theme: ThemeRef | null } | LookupAddress | StepAddress;

const isStep = (s: string | undefined): s is Step => STEPS.some(([id]) => id === s);

/** `/rdLab` is Themes & Radar, `/rdLab/overview/<theme>/<version>` everything about one theme, `/rdLab/<step>/<theme>/<version>` a step of a theme; the ways into a new graph are `/rdLab/graph`,
 * `/rdLab/graph/new`, `/rdLab/graph/extend/<theme>/<version>` and `/rdLab/graph/version/<theme>/<version>`. `signal` is the radar
 * signal a new theme starts from. `/rdLab/theme/<theme>` and `/rdLab/run/<run>` lead to the theme's step. Any other address is Themes & Radar. */
export function parseAddress(pathname: string, search: string): Address {
  const [, , step, ...rest] = pathname.split("/").map(decodeURIComponent);
  if (step === "theme" && rest[0]) return { screen: "find", theme: rest[0] };
  if (step === "run" && rest[0]) return { screen: "find", run: rest[0] };
  if (step === "overview") return { screen: "overview", theme: rest[0] && Number(rest[1]) > 0 ? { taxonomyId: rest[0], version: Number(rest[1]) } : null };
  if (!isStep(step)) return { screen: "start" };
  const signal = new URLSearchParams(search).get("signal") ?? undefined;
  const from = step === "graph" && (rest[0] === "new" || rest[0] === "extend" || rest[0] === "version") ? rest[0] : undefined;
  const [id, version] = from ? rest.slice(1) : rest;
  const theme = id && Number(version) > 0 ? { taxonomyId: id, version: Number(version) } : null;
  if (step !== "graph" || (theme && !from)) return { screen: step, theme };
  return { screen: "graph", theme, from: from && (from === "new" || theme) ? from : "choose", signal };
}

export const stepHref = (step: Step | "overview", theme: ThemeRef | null) => `#/rdLab/${step}${theme ? `/${encodeURIComponent(theme.taxonomyId)}/${theme.version}` : ""}`;

export const overviewHref = (theme: ThemeRef | null) => stepHref("overview", theme);

export function graphHref(from: GraphStart, { theme, signal }: { theme?: ThemeRef; signal?: string } = {}) {
  const path = from === "choose" ? "graph" : `graph/${from}`;
  return `#/rdLab/${path}${theme ? `/${encodeURIComponent(theme.taxonomyId)}/${theme.version}` : ""}${signal ? `?signal=${encodeURIComponent(signal)}` : ""}`;
}

export const go = (href: string) => { window.location.hash = href; };
