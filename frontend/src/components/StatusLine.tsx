import { Fragment } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { listAllRuns } from "../lib/poll";
import { queryKeys } from "../lib/queryClient";
import type { KeyHints } from "../lib/keys";
import { ACTIVE_STATUSES } from "../lib/runs";

const clock = (ms: number) => new Date(ms).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/** The bar at the bottom of every app page (spec app-a1b-layout, slice 1): what waits, how many agents run, when the
 * runs were last fetched, and the keys of the page. A figure nobody received is left out, never shown as zero. */
export function StatusLine({ keys }: { keys: KeyHints }) {
  const waiting = useQuery({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting() });
  const runs = useQuery({
    queryKey: queryKeys.allRuns,
    queryFn: listAllRuns,
    refetchInterval: (q) => (q.state.data?.some((r) => ACTIVE_STATUSES.has(r.status)) ? 3000 : 15000),
  });
  const total = waiting.data?.total;
  const running = runs.data?.filter((r) => ACTIVE_STATUSES.has(r.status)).length;
  return (
    <footer className="app-status">
      {total !== undefined && (
        <a className="app-status-wait" href="#/review">
          {total > 0 ? <b>{total} waiting</b> : "Nothing waiting"}
        </a>
      )}
      {running !== undefined && (
        <span className="app-status-agents" data-running={running > 0 || undefined}>
          {running > 0 && <span className="pulse" aria-hidden="true" />}
          {running === 0 ? "No agent running" : `${running} ${running === 1 ? "agent" : "agents"} running`}
        </span>
      )}
      {runs.data && <span className="app-status-sync">last sync {clock(runs.dataUpdatedAt)}</span>}
      <span className="app-status-keys">
        {keys.map(([k, does], i) => (
          <Fragment key={does}>
            {i > 0 && " · "}
            {k.map((x, j) => <Fragment key={x}>{j > 0 && " "}<kbd>{x}</kbd></Fragment>)} {does}
          </Fragment>
        ))}
      </span>
    </footer>
  );
}
