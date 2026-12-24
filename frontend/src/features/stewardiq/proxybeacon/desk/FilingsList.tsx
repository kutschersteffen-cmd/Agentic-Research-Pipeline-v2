import { useQueries, useQuery } from "@tanstack/react-query";
import { useListSearch } from "../../../../lib/useListSearch";
import { deskApi, deskKeys } from "../deskApi";
import { reviewKeys, reviewsApi, useBlind } from "../reviews";

/** The left pane under the views of Proxy Desk: one line per researched meeting with its ticker and the number of recommendations against. */
export function FilingsList({ open }: { open: string | null }) {
  const meetings = useQuery({ queryKey: reviewKeys.meetings, queryFn: reviewsApi.meetings, staleTime: 30_000 });
  const rows = meetings.data?.meetings ?? [];
  const blind = useBlind();
  const profiles = useQueries({ queries: rows.map((m) => ({ queryKey: deskKeys.profile(m.meeting_id), queryFn: () => deskApi.profile(m.meeting_id), staleTime: 60_000 })) });
  const { shown, search } = useListSearch(rows.map((m, i) => ({ m, ticker: profiles[i]?.data?.ticker ?? "" })), ({ m, ticker }) => `${ticker} ${m.company_name ?? ""}`, "Search filings");
  if (rows.length === 0) return null;
  return (
    <div className="wb-filings">
      <h3>SEC filings</h3>
      {search}
      <ul className="wb-list-views scroll-box" aria-label="SEC filings">
        {shown.map(({ m, ticker }) => (
          <li key={m.meeting_id}>
            <a href={`#/proxybeacon/research?meeting=${encodeURIComponent(m.meeting_id)}`} aria-current={open === m.meeting_id ? "page" : undefined}>
              {ticker && <span className="wb-ticker">{ticker}</span>}<span>{m.company_name ?? m.meeting_id}</span>
              {!(blind && m.rated < m.items) && <span className="wb-against" aria-label={`${m.against_items + m.abstain_items} against`}>{m.against_items + m.abstain_items}</span>}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
