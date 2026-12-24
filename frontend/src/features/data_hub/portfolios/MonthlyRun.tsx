import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { announce } from "../../../lib/announce";
import { previousMonth } from "../../../lib/holdings";
import { monthlyRunQuery, portfoliosQuery } from "./queries";
import { Icon } from "../../../components/Icon";

const STATUS: Record<string, string> = { ok: "Loaded", missing: "Missing", failed: "Failed", taken_back: "Taken back" };
const statusText = (status: string) => STATUS[status] ?? status;

/** What a month's run needs, whether it is there, and the button that starts the run by hand. */
export function MonthlyRun() {
  const [month, setMonth] = useState(() => previousMonth(new Date()));
  const query = monthlyRunQuery(month);
  const { data: status, error } = useQuery(query);
  const portfolios = useQuery(portfoliosQuery).data;
  const nameOf = (id: string) => portfolios?.find((p) => p.portfolio_id === id)?.name ?? id;
  const queryClient = useQueryClient();
  const run = useMutation({
    mutationFn: async () => {
      const result = await api.runMonth(month);
      return result.status === "ran" ? `Month ${month} ran: ${result.alerts} new alerts, ${result.triggers} triggers` : `Month ${month} is blocked`;
    },
    onSuccess: announce,
    onSettled: () => queryClient.invalidateQueries({ queryKey: query.queryKey }),
  });
  const failure = run.error ?? error;
  return (
    <section>
      <h2>Monthly run</h2>
      <div className="pf-filters">
        <label className="pf-field">Month<input type="month" value={month} onChange={(e) => { setMonth(e.target.value); run.reset(); }} /></label>
        <button type="button" onClick={() => run.mutate()} disabled={run.isPending || !month} aria-busy={run.isPending}><Icon name="Start" />Run now</button>
      </div>
      {failure && <p className="error-text" role="alert">{failure.message}</p>}
      {run.data && <p role="status">{run.data}</p>}
      {status && (
        <>
          <div className="table-wrap pf-scroll">
            <table className="data-table pf-table">
              <thead><tr><th>Load</th><th>Status</th></tr></thead>
              <tbody>
                {Object.entries(status.holdings).map(([portfolioId, state]) => <tr key={portfolioId}><td>Holdings: {nameOf(portfolioId)}</td><td>{statusText(state)}</td></tr>)}
                <tr><td>ESG ({status.esg.provider})</td><td>{statusText(status.esg.status)}</td></tr>
              </tbody>
            </table>
          </div>
          {status.blocked_reasons.length > 0
            ? <ul>{status.blocked_reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
            : <p className="muted">All loads are ok: the month can run.</p>}
        </>
      )}
    </section>
  );
}
