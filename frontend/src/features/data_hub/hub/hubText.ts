import { dayText } from "../release/format";
import { entriesBreak } from "../checks/text";
import type { Feed, FeedName, FileFeed, Load, Overview, Point } from "./api";

// What the Overview and the Feeds pages say, worked out from the server's answer. No request and no screen here.

export type Way = { label: string; href: string };
export type Next = { title: string; text: string; ways: Way[] };

export const FILE_FEEDS: Record<FileFeed, string> = { security_master: "Security Master", holdings: "holdings", index: "index weights", esg: "ESG data" };
export const isFileFeed = (feed: string): feed is FileFeed => feed in FILE_FEEDS;
/** The page above every feed, load and load wizard. */
export const FEEDS = { label: "Feeds", href: "#/feeds" };
export const FEED_NAMES: Record<FeedName, string> = { security_master: "Security Master", holdings: "Holdings", index: "Index weights", esg: "ESG data", news: "News", dataset: "Argus datasets" };
export const feedHref = (feed: FeedName) => `#/feeds/${feed}`;
export const loadHref = (load: Pick<Load, "load_id">) => `#/feeds/loads/${encodeURIComponent(load.load_id)}`;
/** Loads recorded before the Data Hub kept states have no page of their own. */
export const hasPage = (load: Load) => load.state_id !== null || load.status === "rejected";

export function wizardHref(feed: FileFeed, source?: string | null, date?: string | null): string {
  const query = new URLSearchParams({ ...(source && { source }), ...(date && { date }) });
  return `#/feeds/load/${feed}${query.size ? `?${query}` : ""}`;
}

export const LOAD_STATUS: Record<Load["status"], string> = {
  new: "In the new state", waiting: "Waits for release", in_use: "In use", earlier: "Earlier", undone: "Undone", replaced: "Replaced", rejected: "Not loaded",
};
export const CHANNEL: Record<Feed["channel"], string> = { file: "File", api: "Provider", argus: "Argus View" };

/** `1 row`, `2,124 rows`. */
export const counted = (n: number, one: string, more = `${one}s`) => `${n.toLocaleString("en")} ${n === 1 ? one : more}`;
const points = (n: number) => counted(n, "point");
const SOLVED_ELSEWHERE: Partial<Record<Point["kind"], Way>> = {
  unmatched: { label: "Match", href: "#/securityMaster" },
  listed_twice: { label: "Compare", href: "#/securityMaster?tab=twice" },
};

/** What follows the kind in a point's id: a portfolio, `index:<index>`, or a load. */
export const sourceOf = (point: Pick<Point, "point_id">) => point.point_id.slice(point.point_id.indexOf(":") + 1);

/** Where a point is solved; null when it is decided in its own panel. */
export function wayOf(point: Point, asOf: string | null | undefined): Way | null {
  if (point.kind === "missing_holdings") return { label: "Load file", href: wizardHref("holdings", sourceOf(point), asOf) };
  return SOLVED_ELSEWHERE[point.kind] ?? null;
}

/** Nothing in use, nothing loaded, nothing sent: the first start. */
export const isEmpty = (o: Overview) => !o.in_use && !o.new && !o.waiting;
const missing = (o: Overview) => o.feeds.filter((f) => f.status === "behind" || f.status === "failed");
/** No open point, no new state and no feed behind. */
export const isCurrent = (o: Overview) => !isEmpty(o) && !o.new && !o.waiting && o.points.length === 0 && missing(o).length === 0;

/** The one thing to do next, for a page that has data. `errors` are the entries that break a rule of Data Checks. */
export function nextOf(o: Overview, errors = 0): Next {
  if (o.new) return nextOfNewState(o, o.new);
  if (o.waiting) return nextOfWaiting(o.waiting);
  const [first] = missing(o);
  if (first) return nextOfMissing(first);
  if (o.points.length > 0) {
    return { title: `${points(o.points.length)} to decide in the data in use`, text: "There is no new state. The data in use stays as it is until one is released.", ways: [] };
  }
  if (errors > 0) return { title: entriesBreak(errors), text: "The data in use stays as it is.", ways: [] };
  const by = o.in_use?.released_at ? `, released ${dayText(o.in_use.released_at)}${o.in_use.released_by ? ` by ${o.in_use.released_by}` : ""}` : "";
  return { title: "All data is current", text: `In use: data of ${dayText(o.in_use?.as_of)}${by}.`, ways: o.in_use?.released_at ? [{ label: "What changed", href: `#/release/states/${encodeURIComponent(o.in_use.state_id)}` }] : [] };
}

function nextOfNewState(o: Overview, state: NonNullable<Overview["new"]>): Next {
  const name = state.as_of ? `the state of ${dayText(state.as_of)}` : "the new state";
  const stops = o.points.filter((p) => p.effect === "stops");
  const undecided = o.points.length - stops.length;
  if (stops.length > 0) {
    const more = stops.length > 2 ? ` And ${stops.length - 2} more.` : "";
    const first = stops.slice(0, 2);
    const ways = first.flatMap((p) => wayOf(p, state.as_of) ?? []).filter((way, i, all) => all.findIndex((w) => w.label === way.label) === i);
    return { title: `${points(stops.length)} ${stops.length === 1 ? "stops" : "stop"} ${name}`, text: `${first.map((p) => `${p.title}.`).join(" ")}${more}`, ways };
  }
  const release = o.waiting ? [] : [{ label: "Compare and send for release", href: "#/release" }];
  const after = o.waiting ? ` It can be sent once ${o.waiting.name} is released or taken back.` : "";
  if (undecided > 0) return { title: `${points(undecided)} to decide`, text: `They do not stop ${name}. What stays open is shown to the person who releases it.${after}`, ways: release };
  return { title: `${name[0].toUpperCase()}${name.slice(1)} is ready`, text: `Everything loaded is matched and decided.${after}`, ways: release };
}

function nextOfWaiting(state: NonNullable<Overview["waiting"]>): Next {
  const sent = state.prepared_by ? `Sent by ${state.prepared_by}. ` : "";
  const ways = [{ label: "Open release", href: "#/release" }];
  if (state.status === "failed") return { title: `${state.name} could not be released`, text: `${state.error ?? "No reason was given."} The data in use has not changed.`, ways };
  if (state.status === "applying") return { title: `${state.name} is being released`, text: "Everyone sees the data in use until it is done.", ways };
  if (state.status === "scheduled") return { title: `${state.name} takes effect on ${dayText(state.effective_on)}`, text: "Until then everyone sees the data in use.", ways };
  return { title: `${state.name} waits for release`, text: `${sent}The data in use has not changed.`, ways };
}

function nextOfMissing(feed: Feed): Next {
  const text = feed.in_use_as_of ? `In use is the data of ${dayText(feed.in_use_as_of)}.` : "Nothing is in use yet.";
  const byFile = isFileFeed(feed.feed) && !feed.can_pull;
  const way = byFile ? { label: "Load file", href: wizardHref(feed.feed as FileFeed, null, feed.needed_as_of) } : { label: "Open feed", href: feedHref(feed.feed) };
  return { title: missingTitle(feed), text, ways: [way] };
}

function missingTitle(feed: Feed): string {
  if (feed.status === "failed") return `${feed.name}: ${feed.status_text.toLowerCase()}`;
  if (!feed.needed_as_of) return `${feed.name} is behind`;
  const verb = feed.feed === "holdings" || feed.feed === "index" ? "are" : "is";
  return `${feed.name} of ${dayText(feed.needed_as_of)} ${verb} missing`;
}

// --- the time axis ---

const DAY_MS = 86_400_000;
const MOST_MONTHS = 12;
const time = (day: string) => Date.parse(`${day.slice(0, 10)}T00:00Z`);
export type Axis = { months: { label: string; at: number }[]; needed: { day: string; at: number } | null; at: (day: string) => number };

/** From the oldest date (at most a year back) to today; a date before that stands at the left end. Positions are percent of the width. */
export function axisOf(feeds: Feed[], today: string): Axis {
  const days = feeds.flatMap((f) => [f.in_use_as_of, f.new_as_of, f.needed_as_of]).filter((d): d is string => !!d).map(time);
  const last = new Date(Math.max(time(today), ...days));
  const earliest = Date.UTC(last.getUTCFullYear(), last.getUTCMonth() - MOST_MONTHS, 1);
  const oldest = new Date(Math.max(Math.min(...days, last.getTime()), earliest));
  const start = Date.UTC(oldest.getUTCFullYear(), oldest.getUTCMonth(), 1);
  const span = last.getTime() + 3 * DAY_MS - start;
  const at = (t: number) => Math.round(Math.min(98, Math.max(1, (100 * (t - start)) / span)) * 10) / 10;
  const months = [];
  for (let d = new Date(start); d.getTime() <= last.getTime(); d = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1))) {
    months.push({ label: d.toLocaleString("en", { month: "short", timeZone: "UTC" }), at: at(d.getTime()) });
  }
  const step = Math.ceil(months.length / 6);
  const needed = feeds.map((f) => f.needed_as_of).filter((d): d is string => !!d).sort().at(-1);
  return { months: months.filter((_, i) => i % step === 0), needed: needed ? { day: needed, at: at(time(needed)) } : null, at: (day) => at(time(day)) };
}
