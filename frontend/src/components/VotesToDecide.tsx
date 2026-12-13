import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { dateText, voteKeys, votesApi } from "../features/stewardiq/proxybeacon/votes";
import { queryKeys } from "../lib/queryClient";

/** The StewardIQ overview's section on ballots: how many votes wait on a person and the earliest meeting among them. */
export function VotesToDecide() {
  const waiting = useQuery({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting() });
  const meetings = useQuery({ queryKey: voteKeys.meetings, queryFn: votesApi.meetings });
  const n = waiting.data?.ballots;
  const dates = (meetings.data ?? []).flatMap((m) => (m.meeting_date ? [m.meeting_date] : [])).sort();
  return (
    <section className="wsp-box" aria-label="Votes to decide">
      <div className="wsp-box-head">
        <h2>Votes to decide {n !== undefined && <span>{n}</span>}</h2>
        <a href="#/proxybeacon">ProxyBeacon</a>
      </div>
      {n === undefined ? (
        <p className="muted">{waiting.isError ? "Votes could not be loaded." : "Loading…"}</p>
      ) : n === 0 ? (
        <p className="muted">No vote waits on a person.</p>
      ) : (
        <p className="muted">{n} {n === 1 ? "recommendation waits" : "recommendations wait"} on a person{dates[0] ? `. Earliest meeting ${dateText(dates[0])}.` : "."}</p>
      )}
    </section>
  );
}
