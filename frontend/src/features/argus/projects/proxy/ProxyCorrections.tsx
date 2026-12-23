import "./proxy.css";
import { useQuery } from "@tanstack/react-query";
import { policyPath } from "../../../stewardiq/proxybeacon/policies";
import { CAUSE, DIRECTION } from "../../../stewardiq/proxybeacon/reviews";
import { dateText, errorDetail } from "../../../stewardiq/proxybeacon/votes";
import { SearchList } from "../SearchList";
import { correctionsQuery, meetingHref } from "./meetings";

/** Below the shared calibration page: where the proxy team rated an item of the project's meetings differently, and why. */
export function ProxyCorrections() {
  const corrections = useQuery(correctionsQuery);
  return (
    <section className="aprj-body pxu-corrections" aria-labelledby="pxu-corrections">
      <h2 id="pxu-corrections" className="aprj-sub">Corrections from the proxy team</h2>
      {corrections.isError && <p className="error-text" role="alert">The corrections could not be loaded: {errorDetail(corrections.error)}</p>}
      {corrections.data?.length === 0 && <p className="muted">None yet. They appear when the proxy team rates a released item differently in Proxy Desk.</p>}
      {!!corrections.data?.length && (
        <SearchList label="Corrections" items={corrections.data} text={(c) => `${c.company_name ?? ""} ${c.description ?? ""} ${c.reason ?? ""}`}>
          {(shown) => (
            <table className="plain-table">
              <thead><tr><th scope="col">Meeting and item</th><th scope="col">Change</th><th scope="col">Reason</th><th scope="col">Next step</th></tr></thead>
              <tbody>
                {shown.map((c) => (
                  <tr key={c.item_id}>
                    <td className="pxu-wrap"><a href={meetingHref(c.meeting_id, c.item_id)}>{c.company_name}{c.meeting_date && `, ${dateText(c.meeting_date)}`}</a><br /><span className="muted">{c.description}</span></td>
                    <td>{DIRECTION[c.policy_direction] ?? c.policy_direction} → {DIRECTION[c.direction]}</td>
                    <td className="pxu-wrap">{c.reason}{c.cause && <span className="muted"> ({CAUSE[c.cause].toLowerCase()})</span>}</td>
                    <td><a href={`#${policyPath(c.policy_version)}`}>Open the policy</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SearchList>
      )}
    </section>
  );
}
