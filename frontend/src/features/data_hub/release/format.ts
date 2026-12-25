import { dateText } from "../../../lib/runs";
import type { S } from "../../../types";
import { formatCount } from "../portfolios/format";
import type { HubState } from "./api";

/** The date a state or a holding is for: `30 Nov 2026`. A day without a time is read in local time, so that it never moves. */
export const dayText = (day: string | null | undefined): string => (day ? dateText(`${day.slice(0, 10)}T00:00`) : "no date");

const number = (digits: number) => new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const [ONE, TWO] = [number(1), number(2)];
export const percent = (value: number | null) => (value === null ? "–" : `${TWO.format(value)}%`);

/** A difference with its sign: `+1.9%`, `−3`. */
const signed = (value: number, text: string) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${text}`;
export const change = (value: number | null) => (value === null ? "–" : signed(value, `${ONE.format(Math.abs(value))}%`));
export const difference = ({ before, now }: S["BeforeNow"]) => (now === before ? "no change" : signed(now - before, formatCount(Math.abs(now - before))));

type ReleasedState = Pick<HubState, "as_of" | "released_at" | "released_by"> & { loads: Pick<S["HubLoad"], "feed" | "source_id" | "as_of" | "status">[] };

/** `Holdings of 30 Nov 2026, released 22 Dec 2026 by A. Keller`. A release is named only when it brought these holdings of every one of
 * the portfolios; holdings older than the first release have none. */
export function holdingsText(states: ReleasedState[], asOf: string, portfolios: string[]): string {
  const broughtBy = (portfolio: string) => states.find((state) => state.loads.some((load) =>
    load.feed === "holdings" && load.as_of === asOf && (load.status === "in_use" || load.status === "earlier") && load.source_id === portfolio));
  const [release, ...others] = portfolios.map(broughtBy);
  const what = `Holdings of ${dayText(asOf)}`;
  if (!release?.released_at || others.some((other) => other !== release)) return what;
  return `${what}, released ${dateText(release.released_at)}${release.released_by ? ` by ${release.released_by}` : ""}`;
}

/** The page above the pages of a release. */
export const RELEASE = { label: "Release", href: "#/release" };
