import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LoadError } from "../../../../../components/LoadError";
import { errorDetail } from "../../../../../lib/barrier";
import { when } from "../../../../../lib/runs";
import { useCanEdit } from "../../useCanEdit";
import { SearchList } from "../../SearchList";
import { impactApi, impactKey, useFinds, useSearchSchedule, type LastSearch } from "./impactApi";
import { lastError } from "../../../../../lib/storing";

/** What became of the newest search; without it an engine that refuses looks like a web without reports. */
const LAST: Record<LastSearch["state"], string> = { queued: "The search waits for its turn.", running: "The search is running. It takes a few minutes.", done: "Last search finished:", cancelled: "The last search was stopped:", failed: "The search engine refused the last search, so it is not complete. Try again later. Asked:" };
const STATE = { new: "New", useful: "Useful", dismissed: "Not useful" } as const;

/** Results → New reports: what the web search found for issuers without a current report. A person decides about each. */
export function ReportFinds() {
  const canEdit = useCanEdit();
  const queryClient = useQueryClient();
  const again = () => queryClient.invalidateQueries({ queryKey: impactKey });
  const { data, error } = useFinds();
  const { data: schedule } = useSearchSchedule();
  const search = useMutation({ mutationFn: impactApi.searchReports, onSuccess: again });
  const weekly = useMutation({ mutationFn: (enabled: boolean) => impactApi.saveSchedule(enabled, schedule!.interval_hours!), onSuccess: again });
  const decide = useMutation({ mutationFn: ({ id, decision }: { id: number; decision: "useful" | "dismissed" }) => impactApi.decideFind(id, decision), onSuccess: again });
  const failed = lastError(search, weekly, decide);
  if (error) return <LoadError what="The reports" error={error} />;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  const last = data.last_search;
  const going = last?.state === "queued" || last?.state === "running";
  return (
    <>
      <p>ARP asks a search engine for each issuer with a bond no report covers, or whose newest report is almost a year old. Only the name of the issuer leaves ARP. A find is a hint: nothing is loaded and no figure changes.</p>
      {canEdit && (
        <div className="gbc-actions">
          <button type="button" disabled={search.isPending || going} onClick={() => search.mutate()}>Search now</button>
          {schedule && <label className="inline-label"><input type="checkbox" checked={schedule.enabled} disabled={weekly.isPending} onChange={(e) => weekly.mutate(e.target.checked)} /> Search every week</label>}
        </div>
      )}
      {last && <p className="muted" role="status" data-need={last.state === "failed" || undefined}>{LAST[last.state]}{going ? "" : ` ${when(last.asked_at)}`}</p>}
      {failed && <p className="error-text" role="alert">{errorDetail(failed)}</p>}
      {data.finds.length === 0 ? <p className="scr-empty">Nothing found yet.</p> : (
        <SearchList label="Finds" items={data.finds} text={(f) => `${f.issuer} ${f.title} ${f.url}`}>
          {(shown) => (
            <table className="plain-table gbi-criteria">
              <thead><tr><th scope="col">Issuer</th><th scope="col">Found</th><th scope="col">Status</th></tr></thead>
              <tbody>
                {shown.map((f) => (
                  <tr key={f.find_id}>
                    <td>{f.issuer}</td>
                    <td><a href={f.url} target="_blank" rel="noreferrer">{f.title}</a><small className="muted gbo-under">{new URL(f.url).hostname}, {when(f.found_at)}</small></td>
                    <td>
                      {f.state === "new" && canEdit ? (
                        <div className="gbc-actions">
                          <button type="button" className="btn-ghost" disabled={decide.isPending} onClick={() => decide.mutate({ id: f.find_id, decision: "useful" })}>Useful</button>
                          <button type="button" className="btn-ghost" disabled={decide.isPending} onClick={() => decide.mutate({ id: f.find_id, decision: "dismissed" })}>Not useful</button>
                        </div>
                      ) : <span data-need={f.state === "new" || undefined}>{STATE[f.state]}</span>}
                      {f.decided_by && <small className="muted gbo-under">{f.decided_by}</small>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SearchList>
      )}
    </>
  );
}
