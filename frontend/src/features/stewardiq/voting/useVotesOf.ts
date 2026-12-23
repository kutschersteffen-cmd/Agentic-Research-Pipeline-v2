import { useQuery } from "@tanstack/react-query";
import { votingApi, votingKeys } from "./api";
import { meetingsOf, type Company } from "./company";
import type { Filters } from "./filters";
import type { Look } from "./look";

/** The route gives at most so many lines; no company has that many. */
const MOST = 500;

/** Every vote line on one company. */
export function useVotesOf(company: { filters: Filters } | null) {
  const filters = company?.filters ?? {};
  const found = useQuery({ queryKey: votingKeys.lines(filters, { limit: MOST }), queryFn: () => votingApi.lines(filters, { limit: MOST }), enabled: company !== null, staleTime: 5 * 60_000 });
  return { lines: found.data?.items, error: found.error };
}

const inYear = (year: string[] | undefined) => (date: string) => !year?.length || year.includes(date.slice(0, 4));

/** The meetings of the chosen year, the newest first, and the one the agenda shows. */
export function useAgenda(company: Company, year: string[] | undefined, look: Look) {
  const { lines, error } = useVotesOf(company);
  const meetings = meetingsOf(lines ?? []).filter((m) => inYear(year)(m.date)).reverse();
  return { loading: !lines, error, meetings, meeting: meetings.find((m) => m.id === look.meeting) ?? meetings[0] };
}
