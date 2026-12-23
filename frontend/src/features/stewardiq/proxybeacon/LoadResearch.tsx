import { useContext, useDeferredValue, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { PanelHideContext } from "../../../lib/contextPanel";
import { nItems, reviewKeys, reviewsApi } from "./reviews";
import { dateText, errorDetail } from "./votes";

/** The panel "Load research": pick a meeting, ARP fetches the company's proxy statement and reads its facts, then the meeting opens. */
export function LoadResearch() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const hidePanel = useContext(PanelHideContext);
  const [company, setCompany] = useState("");
  const asked = useDeferredValue(company.trim());
  const list = useQuery({ queryKey: reviewKeys.loadable(asked), queryFn: () => reviewsApi.loadable(asked), placeholderData: keepPreviousData });
  const load = useMutation({ mutationFn: reviewsApi.load, onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  // Only while the panel is still there: a person who went elsewhere stays there.
  const start = (id: string) => load.mutate(id, {
    onSuccess: (r) => {
      if (r.facts_stored === 0) return;
      hidePanel();
      navigate(`/proxybeacon?meeting=${encodeURIComponent(id)}`);
    },
  });
  return (
    <div className="pd-detail">
      <p>ARP fetches the proxy statement the company filed with the SEC before the meeting and reads its facts, each with a quote. This takes a few minutes.</p>
      <label className="pd-find">Company<input type="search" value={company} placeholder="Part of the name" onChange={(e) => setCompany(e.target.value)} /></label>
      <div className="pd-status" role="status">
        {load.isPending && "Reading the proxy statement… The meeting opens when it is done."}
        {load.data?.facts_stored === 0 && `No facts were found in “${load.data.title}”.`}
        {load.isError && <p className="error-text">{errorDetail(load.error)}</p>}
      </div>
      {list.isError && <p className="error-text" role="alert">The meetings could not be loaded: {errorDetail(list.error)}</p>}
      <div className="pd-scroll pd-loadable" tabIndex={0} role="region" aria-label="Meetings without research">
        <table className="pd-table pd-big">
          <tbody>
            {list.data?.map((m) => (
              <tr key={m.meeting_id}>
                <td><strong>{m.company_name}</strong><span className="pd-quiet pd-line">{m.meeting_date ? dateText(m.meeting_date) : "No date"}, {nItems(m.items)}</span></td>
                <td className="pd-n"><button type="button" className="secondary" disabled={load.isPending} aria-label={`Load ${m.company_name}, ${m.meeting_date ? dateText(m.meeting_date) : "no date"}`} onClick={() => start(m.meeting_id)}>{load.isPending && load.variables === m.meeting_id ? "Loading…" : "Load"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.isPending && <p className="pd-quiet">Loading meetings…</p>}
        {list.data?.length === 0 && <p className="pd-quiet">No meeting to load. ARP reads the proxy statements (DEF 14A) of companies that file with the SEC.</p>}
      </div>
    </div>
  );
}
