import { HoldButton } from "../../../../../components/ui/HoldButton";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LoadError } from "../../../../../components/LoadError";
import { errorDetail } from "../../../../../lib/barrier";
import { dayMonth } from "../../../../../lib/issuer360";
import { when } from "../../../../../lib/runs";
import { DownloadFile } from "./DownloadFile";
import { fileUrl, impactApi, impactKey, useReleaseState, useSaved, useSavedOne } from "./impactApi";
import { amountText } from "./words";

/** Calculates the saved result once more from what was saved with it. */
function Checked({ id }: { id: string }) {
  const { data, error } = useSavedOne(id);
  if (error) return <LoadError what="The result" error={error} />;
  if (!data) return <span className="muted loading" role="status">Calculating…</span>;
  return <span role="status">{data.same_again ? "Same result again" : <span className="error-text">Gives another result now</span>}</span>;
}

/** What still has to be done before the result may leave ARP, or the button that releases it. */
function Release({ id }: { id: string }) {
  const queryClient = useQueryClient();
  const { data, error } = useReleaseState(id);
  const release = useMutation({ mutationFn: () => impactApi.release(id), onSuccess: () => queryClient.invalidateQueries({ queryKey: impactKey }) });
  if (error) return <LoadError what="The release" error={error} />;
  if (!data) return <span className="muted loading" role="status">Loading…</span>;
  if (data.missing.length > 0) return <div data-need><ul className="gbi-missing">{data.missing.map((m) => <li key={m}>{m}</li>)}</ul></div>;
  return <><HoldButton disabled={release.isPending} aria-busy={release.isPending} onHold={() => release.mutate()}>Release</HoldButton>{release.isError && <span className="error-text gbo-under" role="alert">{errorDetail(release.error)}</span>}</>;
}

/** Results → Saved results: each keeps its holdings, figures, exchange rates and rules, so it can be calculated again later. */
export function SavedResults({ portfolio }: { portfolio: string }) {
  const { data, error } = useSaved(portfolio);
  const [checked, setChecked] = useState<string[]>([]);
  const [asked, setAsked] = useState<string[]>([]);
  if (error) return <LoadError what="The saved results" error={error} />;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  if (data.length === 0) return <p className="scr-empty">No result saved yet. Save one in the overview.</p>;
  return (
    <>
      <div className="wb-scroll" role="region" aria-label="Saved results" tabIndex={0}>
        <table className="plain-table gbo-table">
          <thead><tr><th scope="col">Holdings of</th><th scope="col" className="gbo-num">Avoided CO₂, t a year</th><th scope="col" className="gbo-num aprj-wide-only">Per EUR 1 million</th><th scope="col" className="aprj-wide-only">Saved</th><th scope="col">Check</th><th scope="col">Release</th><th scope="col">Investor report</th><th scope="col">For auditors</th></tr></thead>
          <tbody>
            {data.map((s) => (
              <tr key={s.calculation_id}>
                <td className="mono">{dayMonth(s.as_of_date)}</td><td className="mono gbo-num">{amountText(s.avoided)}</td><td className="mono gbo-num aprj-wide-only">{amountText(s.per_million)}</td>
                <td className="aprj-wide-only">{when(s.saved_at)} by {s.saved_by}</td>
                <td>{checked.includes(s.calculation_id) ? <Checked id={s.calculation_id} /> : <button type="button" className="btn-ghost" onClick={() => setChecked([...checked, s.calculation_id])}>Calculate again</button>}</td>
                <td>{s.released_by ? <>Released<small className="muted gbo-under">{when(s.released_at!)} by {s.released_by}</small></> : asked.includes(s.calculation_id) ? <Release id={s.calculation_id} /> : <button type="button" className="btn-ghost" onClick={() => setAsked([...asked, s.calculation_id])}>What is missing?</button>}</td>
                <td><DownloadFile label={s.released_by ? "Report" : "Draft"} url={fileUrl.investorReport(s.calculation_id)} name={`green-bond-impact-report-${s.as_of_date}${s.released_by ? "" : "-draft"}.html`} /></td>
                <td><DownloadFile label="Download" url={fileUrl.auditPackage(s.calculation_id)} name={`green-bonds-${s.as_of_date}.zip`} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">A saved result keeps the holdings, figures, exchange rates and rules it was made from. A later correction does not change it. An approver who did not save it releases it, once people have confirmed the figures, the reports and what the investor report quotes. The investor report holds only this result and quotes from the reports, comes out the same every time, and stays marked as a draft until the release, when ARP stores it as a file. The download for auditors holds the result as Excel with formulas, these inputs, the list of the reports and checksums.</p>
    </>
  );
}
