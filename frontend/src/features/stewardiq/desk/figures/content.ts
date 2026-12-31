import type { Figure, FigureRow, Offer, WidgetChartType } from "../../../../components/charts/widget/figure";
import { sum, written } from "../../../../components/charts/widget/figure";
import type { S } from "../../../../types";
import { STAGES, themeName, type ThemeNames } from "../engagementList";
import { ESCALATIONS } from "../engagements";

/** What each widget of the engagement figures (spec engagement-desk, slice 3) shows. Nothing here reads or draws. */

export type Figures = S["EngagementFigures"];
export type Engagement = S["FigureEngagement"];
export type Company = S["FigureCompany"];
export type Emitter = S["EmissionsCompany"];
export type Kind = S["FigureWidget"]["kind"];
/** The engagements (and, on the page Companies, the companies of the list) behind a mark. */
export type Behind = { title: string; engagements: Engagement[]; companies?: Company[]; emitters?: Emitter[] };

export type Shown = {
  /** The chosen year first, then the years it is compared with. */
  years: Figures[];
  /** The year before, which stands behind the running total without a comparison. */
  before?: Figures;
  /** What `By sector`, `By region` and `By theme` count: engagements, or the companies of the list. */
  counts: "engagements" | "list";
  /** The names of the themes today; without them the shipped ones. */
  themes?: ThemeNames;
  onOpen?: (behind: Behind) => void;
};
export type Content = { figure: Figure; /** Heads the first column of the table. */ rowName: string; subtitle?: string; note?: string; offer: Offer };

export const FIRST_YEAR = 2024;
export const COUNTED_TWICE = "A company with two themes counts in both.";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const COVERED = "Under Transition engagement";
const NOT_YET = "Not yet";
const TARGET_NAME = "Target";
const [BLUE, TEAL, TARGET, GREY] = [0, 2, 3, 5];
const YEAR_COLORS = [BLUE, GREY, 4, TEAL, 1, TARGET]; // the newest year first

export const count = (n: number): string => n.toLocaleString("en-US");
export const percent = (n: number): string => `${n.toLocaleString("en-US", { maximumFractionDigits: 1 })} %`;
export const plural = (n: number, one: string, many = `${one}s`): string => `${count(n)} ${n === 1 ? one : many}`;

/** How many months of `year` have begun. */
const monthsOf = (year: number, now: Date): number =>
  year < now.getUTCFullYear() ? 12 : year === now.getUTCFullYear() ? now.getUTCMonth() + 1 : 0;
const monthOf = (day: string): number => Number(day.slice(5, 7)) - 1;

/** The target at the end of each month: level until March, then straight from quarter end to quarter end, as the server draws it. */
export function targetOfMonths(target: number[], year: number): number[] {
  const end = (month: number) => Date.UTC(year, month + 1, 0);
  return MONTHS.map((_, m) => {
    const q = Math.floor(m / 3);
    if (q === 0) return target[0];
    const [from, to] = [end(q * 3 - 1), end(q * 3 + 2)];
    return target[q - 1] + ((end(m) - from) / (to - from)) * (target[q] - target[q - 1]);
  });
}

type Draft = Pick<Content, "rowName" | "subtitle" | "note"> & Omit<Figure, "title"> & { splits?: boolean };
function content(title: string, { rowName, subtitle, note, splits, ...figure }: Draft): Content {
  const { compared, series, additive, overTime } = figure;
  return { figure: { ...figure, title }, rowName, subtitle, note, offer: { compared: compared ? series.length : 1, additive, overTime, splits } };
}
const yearSeries = (years: Figures[]) => years.map((y, i) => ({ name: String(y.year), color: YEAR_COLORS[Math.min(i, YEAR_COLORS.length - 1)] }));
const largestFirst = (a: FigureRow, b: FigureRow) => sum(b.values) - sum(a.values) || a.label.localeCompare(b.label);

function trend({ years, before, onOpen }: Shown, now: Date): Content {
  const [chosen] = years;
  const drawn = [...(years.length === 1 && before ? [chosen, before] : years)];
  const series = yearSeries(drawn).reverse(); // the chosen year is drawn last, on top
  const upTo = (y: Figures, month: number) => y.engagements.filter((e) => monthOf(e.answered_on) <= month);
  const target = years.length === 1 ? chosen.targets.total : null;
  const rows = MONTHS.map((label, m) => {
    const engagements = upTo(chosen, m);
    return {
      key: label, label, values: [...drawn.map((y) => (m < monthsOf(y.year, now) ? upTo(y, m).length : null)).reverse(), ...(target === null ? [] : [target])],
      onOpen: onOpen && engagements.length && m < monthsOf(chosen.year, now) ? () => onOpen({ title: `Until ${label} ${chosen.year}`, engagements }) : undefined,
    };
  });
  return content("Engagements in the year", {
    rows, series: target === null ? series : [...series, { name: TARGET_NAME, color: TARGET, dashed: true }], format: count, overTime: true, ordered: true, compared: years.length > 1, rowName: "Month",
    max: Math.max(4, target ?? 0, ...drawn.map((y) => y.engagements.length)),
    subtitle: "Running total. An engagement counts once the company has answered.",
    note: chosen.engagements.length ? undefined : `No engagement has an answer in ${chosen.year} yet.`,
  });
}

function emissions({ years }: Shown): Content {
  const [chosen] = years;
  const coveredBy = years.map((y) => new Map(y.emissions?.points.map((p) => [monthOf(p.date), p.covered_pct])));
  const target = chosen.target && targetOfMonths(chosen.target, chosen.year);
  const own = years.length > 1 ? yearSeries(years) : [{ name: COVERED, color: TEAL }];
  const from = coveredFrom(chosen.emissions);
  const without = years.filter((y) => y.emissions && y.emissions.points.every((p) => p.covered_pct === null)).map((y) => y.year);
  return content("Financed emissions under Transition engagement", {
    rows: MONTHS.map((label, m) => ({ key: label, label, values: [...coveredBy.map((months) => months.get(m) ?? null).reverse(), ...(target ? [target[m]] : [])] })),
    series: [...own.reverse(), ...(target ? [{ name: TARGET_NAME, color: TARGET, dashed: true }] : [])],
    format: percent, overTime: true, ordered: true, share: true, max: 100, rowName: "Month",
    subtitle: years.length > 1 ? "100 % = all financed emissions, Scope 1 + 2" : `100 % = all financed emissions, Scope 1 + 2. One band per company.`,
    note: without.length ? `No holdings are stored for ${without.reverse().join(" and ")}.` : from && `Holdings are stored from ${MONTHS[monthOf(from)]} ${chosen.year} on.`,
  });
}

type Part = { /** The rows a thing counts in. */ of: (x: Engagement | Company) => string[]; rowName: string; label?: (key: string, themes?: ThemeNames) => string };
const PARTS: Record<"by_sector" | "by_region" | "by_theme", Part> = {
  by_sector: { of: (x) => [x.sector], rowName: "Sector" },
  by_region: { of: (x) => [x.region], rowName: "Region" },
  by_theme: { of: (x) => ("themes" in x ? x.themes : [x.theme_id]), rowName: "Theme", label: themeName },
};

function grouped(kind: keyof typeof PARTS, { years, counts, themes, onOpen }: Shown): Content {
  const [chosen] = years;
  const { of, rowName, label: named } = PARTS[kind];
  const label = (key: string) => named?.(key, themes) ?? key;
  const ofList = counts === "list";
  const engaged = (y: Figures) => y.list.filter((c) => c.state === "engaged");
  const counted = (y: Figures): (Engagement | Company)[] => (ofList ? engaged(y) : y.engagements);
  const many = years.length > 1;
  /** The targets by theme; they count engagements, not companies of the list. */
  const wanted: Record<string, number> = kind === "by_theme" && !ofList && !many ? chosen.targets.themes : {};
  const keys = [...new Set([
    ...[...years.flatMap(counted), ...(ofList && !many ? chosen.list : [])].flatMap(of), ...Object.keys(wanted).filter((key) => wanted[key]),
  ])];
  const number = (things: (Engagement | Company)[], key: string) => things.filter((x) => of(x).includes(key)).length;
  const waiting = chosen.list.filter((c) => c.state !== "engaged");
  const rows = keys.map((key): FigureRow => ({
    key, label: label(key), target: wanted[key],
    values: many ? years.map((y) => number(counted(y), key)) : [number(counted(chosen), key), ...(ofList ? [number(waiting, key)] : [])],
    onOpen: onOpen && (() => onOpen({
      title: `${label(key)}, ${chosen.year}`, engagements: chosen.engagements.filter((e) => of(e).includes(key)),
      ...(ofList && { companies: chosen.list.filter((c) => of(c).includes(key)) }),
    })),
  })).sort(largestFirst);
  const what = ofList ? "Companies on the engagement list" : "Engagements";
  return content(`${what} ${rowName.toLowerCase()}`, {
    rows, rowName, format: count, additive: !(ofList && kind === "by_theme"), compared: many, splits: ofList,
    series: many ? yearSeries(years) : ofList ? [{ name: "Engaged", color: BLUE }, { name: NOT_YET, color: GREY }] : [{ name: "Engagements", color: BLUE }],
    subtitle: [ofList ? (many ? "Engaged companies of the list" : "Companies on the list") : "Engagements", ...(kind === "by_theme" ? [COUNTED_TWICE] : [])].join(". "),
  });
}

/** One row per name, with the engagements it holds; one engagement can stand in several rows. */
function byEngagement(title: string, names: string[], holds: (e: Engagement, name: string) => boolean, { years, onOpen }: Shown, more: Pick<Draft, "rowName" | "subtitle" | "additive">): Content {
  const [chosen] = years;
  const many = years.length > 1;
  return content(title, {
    ...more, format: count, ordered: true, compared: many,
    rows: names.map((label) => ({
      key: label, label, values: years.map((y) => y.engagements.filter((e) => holds(e, label)).length),
      onOpen: onOpen && (() => onOpen({ title: `${label}, ${chosen.year}`, engagements: chosen.engagements.filter((e) => holds(e, label)) })),
    })),
    series: many ? yearSeries(years) : [{ name: "Engagements", color: BLUE }],
  });
}

const hasGoal = (e: Engagement) => e.purpose === "change" && e.result !== "no_goal";
export const RESULTS: Record<string, string> = {
  reached: "Goal reached", partly: "Partly reached", not_reached: "Not reached", finished: "Finished", still_open: "Still open", no_goal: "No goal", information: "Information talk",
};
const CONTACTS: Record<string, string> = {
  call: "Calls", meeting: "Meetings", letter: "Letters", email: "E-mails", shareholder_meeting: "Shareholder meetings", // filings and notes count nowhere
};

function contacts({ years }: Shown): Content {
  const many = years.length > 1;
  return content("Contacts by kind", {
    rows: Object.entries(CONTACTS).map(([kind, label]) => ({ key: kind, label, values: years.map((y) => y.contacts[kind as keyof Figures["contacts"]]) })),
    series: many ? yearSeries(years) : [{ name: "Contacts", color: BLUE }], format: count, additive: true, compared: many, ordered: true, rowName: "Kind",
    subtitle: "One meeting on two themes counts once.",
  });
}

function emitted(title: string, rowName: string, of: (c: Emitter) => [key: string, label: string], { years, onOpen }: Shown): Content {
  const [chosen] = years;
  const many = years.length > 1;
  const emitters = (y: Figures) => y.emissions?.companies ?? [];
  const labels = new Map(years.flatMap(emitters).map(of));
  const within = (y: Figures, key: string) => emitters(y).filter((c) => of(c)[0] === key);
  const total = (y: Figures) => y.emissions?.total_t || 1;
  const share = (y: Figures, companies: Emitter[]) => (100 * sum(companies.map((c) => c.financed_t))) / total(y);
  const rows = [...labels].map(([key, label]): FigureRow => ({
    key, label,
    values: many
      ? years.map((y) => (y.emissions?.total_t ? share(y, within(y, key).filter((c) => c.since)) : null))
      : [share(chosen, within(chosen, key).filter((c) => c.since)), share(chosen, within(chosen, key).filter((c) => !c.since))],
    onOpen: onOpen && (() => onOpen({
      title: `${label}, ${chosen.year}`, emitters: within(chosen, key),
      engagements: chosen.engagements.filter((e) => within(chosen, key).some((c) => c.company_uuid === e.company_uuid)),
    })),
  })).sort(largestFirst);
  return content(title, {
    rows, rowName, format: percent, additive: true, share: true, compared: many, splits: true,
    series: many ? yearSeries(years) : [{ name: COVERED, color: TEAL }, { name: NOT_YET, color: GREY }],
    subtitle: many ? "Share of all financed emissions under Transition engagement" : "Share of all financed emissions",
  });
}

export const KINDS: Record<Kind, { title: string; size: 2 | 3 | 4 | 6; chart: WidgetChartType }> = {
  key_figures: { title: "Key figures", size: 6, chart: "bar" },
  trend: { title: "Engagements in the year", size: 3, chart: "line" },
  emissions: { title: "Financed emissions under Transition engagement", size: 3, chart: "line" },
  by_sector: { title: "By sector", size: 2, chart: "ranking" },
  by_region: { title: "By region", size: 2, chart: "ranking" },
  by_theme: { title: "By theme", size: 2, chart: "ranking" },
  steps: { title: "What engagements with a goal led to", size: 3, chart: "ranking" },
  contacts: { title: "Contacts by kind", size: 3, chart: "ranking" },
  results: { title: "Results", size: 3, chart: "ranking" },
  escalated: { title: "Escalated", size: 3, chart: "ranking" },
  emissions_by_sector: { title: "Financed emissions by sector", size: 3, chart: "ranking" },
  emissions_by_company: { title: "Financed emissions by company", size: 6, chart: "treemap" },
};
export const needsHoldings = (kind: Kind): boolean => kind.startsWith("emissions");

export function contentOf(kind: Exclude<Kind, "key_figures">, shown: Shown, now = new Date()): Content {
  switch (kind) {
    case "trend": return trend(shown, now);
    case "emissions": return emissions(shown);
    case "by_sector": case "by_region": case "by_theme": return grouped(kind, shown);
    case "contacts": return contacts(shown);
    case "steps":
      return byEngagement(KINDS.steps.title, STAGES, (e, step) => hasGoal(e) && STAGES.indexOf(e.step ?? "") >= STAGES.indexOf(step), shown,
        { rowName: "Step", subtitle: "Steps reached. One engagement can count in several." });
    case "results": return byEngagement(KINDS.results.title, Object.values(RESULTS), (e, name) => RESULTS[e.result ?? ""] === name, shown, { rowName: "Result", additive: true });
    case "escalated":
      return byEngagement(KINDS.escalated.title, Object.values(ESCALATIONS).slice(1), (e, name) => e.escalation.some((x) => ESCALATIONS[x.step] === name), shown,
        { rowName: "Step", subtitle: "One engagement can count in several stages." });
    case "emissions_by_sector": return emitted(KINDS.emissions_by_sector.title, "Sector", (c) => [c.sector, c.sector], shown);
    case "emissions_by_company": return emitted(KINDS.emissions_by_company.title, "Company", (c) => [c.company_uuid, c.name], shown);
  }
}

/** The rows of a widget as a table. The months that are still to come are left out. */
export function tableOf({ figure, rowName }: Content): { columns: string[]; rows: { key: string; cells: string[]; onOpen?: () => void }[] } {
  const own = figure.series.filter((s) => !s.dashed).length;
  const last = figure.overTime ? figure.rows.findLastIndex((r) => r.values[own - 1] !== null) + 1 : figure.rows.length;
  return {
    columns: [rowName, ...figure.series.map((s) => s.name)],
    rows: figure.rows.slice(0, last).map((r) => ({ key: r.key, cells: [r.label, ...r.values.map((_, j) => written(figure, r, j))], onOpen: r.onOpen })),
  };
}

export type KeyFigure = { name: string; value: string; hint: string };
/** How far the engagements of the year are from their target. */
function toGo({ year, targets: { total }, engagements }: Figures, now: Date): string | null {
  if (total === null) return null;
  const missing = total - engagements.length;
  if (missing <= 0) return "target reached";
  return year < now.getUTCFullYear() ? `${count(missing)} below the target` : `${count(missing)} to go until the end of the year`;
}

export function keyFigures(y: Figures, now = new Date()): KeyFigure[] {
  const companies = new Set(y.engagements.map((e) => e.company_uuid ?? e.company)).size;
  const ended = (result: string) => y.engagements.filter((e) => e.result === result).length;
  const covered = y.emissions?.points.at(-1)?.covered_pct;
  return [
    { name: "Engagements", value: count(y.engagements.length) + (y.targets.total === null ? "" : ` of ${count(y.targets.total)}`), hint: [y.engagements.length === 0 && y.open > 0 ? `answered, ${y.open} open` : `with ${plural(companies, "company", "companies")}`, toGo(y, now), y.engagements.length > 0 && y.open > 0 && `${y.open} open`].filter(Boolean).join(", ") },
    y.list.length === 0
      ? { name: "Engagement list", value: "–", hint: `No engagement list for ${y.year} yet` }
      : { name: "Engagement list", value: `${y.list.filter((c) => c.state === "engaged").length} of ${y.list.length}`, hint: `engaged in ${y.year}` },
    ...(y.emissions ? [{ name: "Financed emissions", value: covered == null ? "–" : percent(covered), hint: `covered by Transition engagement${y.target ? `, target ${percent(y.target[3])}` : ""}` }] : []),
    { name: "Goals reached", value: count(ended("reached")), hint: [ended("partly") && `${ended("partly")} partly`, ended("not_reached") && `${ended("not_reached")} not`].filter(Boolean).join(", ") },
  ];
}

/** The first day of the year with holdings, when the year began without them. */
export const coveredFrom = (emissions: Figures["emissions"]): string | undefined =>
  emissions?.points[0]?.covered_pct == null ? emissions?.points.find((p) => p.covered_pct !== null)?.date : undefined;

export type Band = { company: Emitter; since: string; from: number; to: number };
/** The covered companies on top of each other, the first engaged at the bottom. */
export function bandsOf(emissions: NonNullable<Figures["emissions"]>): Band[] {
  let top = 0;
  return emissions.companies.filter((c) => c.since).sort((a, b) => a.since!.localeCompare(b.since!) || b.financed_t - a.financed_t).map((company) => {
    const from = top;
    top += (100 * company.financed_t) / emissions.total_t!;
    return { company, since: company.since!, from, to: top };
  });
}
