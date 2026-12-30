import type { S } from "../../../../types";
import type { PaletteName } from "../../../../components/charts/palettes";
import { randomId } from "../../../../lib/randomId";
import { OWN, type Votes } from "../../voting/cube";
import { findCompany, firstCompany, type Company } from "../../voting/company";
import { scopeText, type Sheet } from "../../voting/files";
import { queryOf, type Filters } from "../../voting/filters";
import { READY_MADE, SPECIAL, everyYearIn, fileSubtitle, fromSaved, newWidget, suggestedTitle, toSaved, type Page, type Widget } from "../../voting/layouts";
import type { NameOf } from "../../voting/names";
import { KINDS, contentOf, type Kind, type Shown } from "../figures/content";

/** The charts of the UK Stewardship Code report: widgets of Voting Analytics and of the engagement figures. Nothing here reads or draws. */

export type VotesChart = S["VotesChart"];
export type DeskChart = S["DeskChart"];
export type Chart = VotesChart | DeskChart;
export type Picture = S["ReportPicture"];

/** The page of Voting Analytics whose settings fit a widget. */
export const pageOf = (kind: Widget["kind"]): Page => (["company", "benchmark", "proposals"] as const).find((p) => kind !== "key_figures" && SPECIAL[p].includes(kind)) ?? "overview";

/** The widget as Voting Analytics draws and edits it. */
export const widgetOf = (chart: VotesChart): Widget => ({ ...fromSaved(chart.widget), id: chart.id, filters: undefined });

/** What the chart counts: our own votes of the report's year, unless its filters say otherwise. */
export function filtersOf(chart: VotesChart, year: number): Filters {
  const { year: years, month, against_only, q, ...rest } = chart.filters;
  const chosen = Object.fromEntries(Object.entries(rest).filter(([, values]) => values.length));
  return { source: [OWN], ...chosen, year: years.length ? years.map(String) : [String(year)], ...(month.length && { month: month.map(String) }), ...(against_only && { against_only }), ...(q && { q }) };
}
/** Only what differs from that is stored, so that next year's report counts next year. */
export function withFilters(chart: VotesChart, filters: Filters, year: number): VotesChart {
  const { source, year: years, ...rest } = filters;
  const other = { ...rest, year: years?.join() === String(year) ? undefined : years, source: source?.join() === OWN ? undefined : source };
  const none = { year: [], month: [], company: [], category: [], country: [], region: [], sector: [], source: [], proponent: [], fund: [], legal_entity: [], vote: [], meeting_type: [], pillar: [], topic: [], area: [], guideline: [], against_only: false };
  return { ...chart, filters: { ...none, ...Object.fromEntries(Object.entries(queryOf(other)).filter(([, value]) => value !== undefined)) } };
}
/** The titles charts come with; any other title was written by a person. */
const GIVEN = new Set(["Share against management by category", "Share against management by region", ...Object.values(READY_MADE).flatMap((page) => Object.values(page).flatMap((make) => make().map((w) => w.title)))]);
/** After a change of its settings; the title follows what is shown until a person writes one. */
export function withWidget(chart: VotesChart, next: Widget): VotesChart {
  const before = widgetOf(chart);
  const [was, now] = [suggestedTitle(before), suggestedTitle(next)];
  const follows = was !== now && next.title === before.title && (before.title === was || GIVEN.has(before.title));
  return { ...chart, widget: toSaved(follows ? { ...next, title: now } : next) as VotesChart["widget"] };
}

/** The company a widget of the page Company is about. */
export function companyOf(chart: VotesChart, votes: Votes): Company | undefined {
  if (pageOf(chart.widget.kind) !== "company") return undefined;
  const [asked] = chart.filters.company;
  return (asked ? findCompany(votes, asked) : firstCompany(votes)) ?? undefined;
}

/** Under the title: what the chart shows and which votes it counts. */
export function votesAbout(chart: VotesChart, year: number, names: NameOf, company?: Company): string[] {
  const widget = widgetOf(chart);
  const filters = filtersOf(chart, year);
  const scope = scopeText({ ...(company ? {} : filters), year: everyYearIn(widget.kind) ? undefined : filters.year }, names);
  return [fileSubtitle(widget, company !== undefined), [company?.name, scope].filter(Boolean).join(", ")].filter(Boolean);
}
export const deskAbout = (chart: DeskChart, shown: Shown): string[] =>
  [chart.widget.kind === "key_figures" ? "" : (contentOf(chart.widget.kind, shown).subtitle ?? ""), String(shown.years[0].year)].filter(Boolean);
export const sentences = (about: string[]) => about.map((text) => (/[.!?]$/.test(text) ? text : `${text}.`)).join(" ");

const LOOK = { palette: "App" as PaletteName, values: true };
const votesChart = (section: string, widget: Widget): VotesChart =>
  withFilters({ id: randomId(), section, source: "votes", ...LOOK, widget: toSaved(widget) as VotesChart["widget"], filters: {} as VotesChart["filters"] }, {}, 0);
const deskChart = (section: string, kind: Kind): DeskChart => ({ ...votesChart(section, newWidget("overview")), source: "desk", widget: { kind, table: false, ...KINDS[kind] } });

export type Offer = { group: string; title: string; make: (section: string) => Chart };
const PAGES: Record<Page, string> = { overview: "Voting", proposals: "Voting, proposals", company: "Voting, one company", benchmark: "Voting, comparison" };
/** Every ready-made widget of both, each title once. */
export function catalogue(): Offer[] {
  const seen = new Set<string>();
  const ofVotes = (Object.keys(PAGES) as Page[]).flatMap((page) => Object.entries(READY_MADE[page]).flatMap(([name, make]) => make().flatMap((widget): Offer[] => {
    if (widget.kind === "how_to_read" || widget.kind === "vote_lines" || seen.has(widget.title)) return [];
    seen.add(widget.title);
    return [{ group: page === "overview" ? `Voting, ${name === "E, S and G" ? name : name.toLowerCase()}` : PAGES[page], title: widget.title, make: (section) => votesChart(section, widget) }];
  })));
  const ofDesk = (Object.keys(KINDS) as Kind[]).map((kind): Offer => ({ group: "Engagement", title: kind === "key_figures" ? "Key figures of the engagements" : KINDS[kind].title, make: (section) => deskChart(section, kind) }));
  return [{ group: "Your own", title: "A new chart of votes", make: (section) => votesChart(section, newWidget("overview")) }, ...ofDesk, ...ofVotes];
}

/** What a drawn chart sends to the server. */
export const pictureOf = (chart: Chart, { title, subtitle, columns, rows, png }: Sheet, words: string): Picture => ({ chart_id: chart.id, title, subtitle, columns, rows, png, words, total_rows: null });

const MOST_WORDS = 200_000; // the server takes no more
/** What a drawn chart says, so that the server finds the companies it names. A label that was cut to fit is given in full, from the hint of its mark. */
export function wordsIn(drawn: Element): string {
  const chart = drawn.querySelector(".va-file-chart");
  if (!chart) return "";
  const walker = document.createTreeWalker(chart, NodeFilter.SHOW_TEXT);
  const said: string[] = [];
  while (walker.nextNode()) said.push(walker.currentNode.textContent!.trim());
  const cut = said.filter((text) => text.endsWith("…")).map((text) => text.slice(0, -1).trim());
  const hints = Array.from(chart.querySelectorAll("[data-tip], [aria-label]"), (mark) => `${mark.getAttribute("data-tip") ?? ""}\n${mark.getAttribute("aria-label") ?? ""}`);
  return [said.join(" "), ...hints.filter((hint) => cut.some((text) => hint.includes(text)))].join("\n").slice(0, MOST_WORDS);
}
