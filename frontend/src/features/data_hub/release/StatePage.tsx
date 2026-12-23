import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { dateText, when } from "../../../lib/runs";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { formatCount } from "../portfolios/format";
import { useHubAccess } from "./access";
import { approveGoingBack, askToGoBack, compareQuery, neverGoesBack, refusalOf, refuseGoingBack, stateQuery, statesQuery, useStep, withdrawGoingBack, type HubState } from "./api";
import { dayText } from "./format";
import { HubPage, NotRead, Section } from "./parts";
import { ReasonPanel } from "./ReasonPanel";
import { StateComparison, datesBefore } from "./StateComparison";

/** `#/release/states/<id>`: one released state, and the way back to the one before it. */
export function StatePage({ id }: { id: string }) {
  const query = useQuery(stateQuery(id));
  const state = query.data;
  return (
    <HubPage title={state?.name ?? "State"}>
      <p className="page-what"><a href="#/release/states">Back to Earlier states</a></p>
      {state ? <State state={state} /> : <NotRead read={query} failed="The state could not be loaded. The data in use has not changed." />}
    </HubPage>
  );
}

/** The date of the state before: its own, or for the first release the newest date the portfolios had. */
function useDateBefore(id: string): string {
  const states = useQuery(statesQuery).data ?? [];
  const compared = useQuery(compareQuery(id)).data;
  const before = states[states.findIndex((state) => state.state_id === id) + 1];
  const day = before?.as_of ?? (compared && datesBefore(compared)[0]);
  return day ? dayText(day) : "the state before";
}

function State({ state }: { state: HubState }) {
  const { mayPrepare } = useHubAccess();
  const [asking, setAsking] = useState(false);
  const before = useDateBefore(state.state_id);
  const inUse = state.status === "in_use" && state.released_at !== null;
  return (
    <>
      <div className="dr-status">
        <div>
          <h2>{inUse ? "In use" : "Not in use"}</h2>
          <p>{[state.released_at && `Released ${dateText(state.released_at)}${state.released_by ? ` by ${state.released_by}` : ""}`, state.prepared_by && `prepared by ${state.prepared_by}`].filter(Boolean).join(", ")}</p>
        </div>
        {inUse && mayPrepare && !state.going_back && <span className="wg-actions"><button type="button" onClick={() => setAsking(true)}>{`Go back to ${before}`}</button></span>}
      </div>
      {inUse && state.going_back && <GoingBack state={state} request={state.going_back} before={before} />}
      <StateComparison state={state} />
      {state.loads.length > 0 && <Loads loads={state.loads} />}
      {asking && (
        <ReasonPanel title={`Go back to ${before}`} action="Ask to go back" onClose={() => setAsking(false)} onSend={(reason) => askToGoBack(state.state_id, reason)}
          explanation={`Portfolios and Companies show ${before} again once an approver agrees. ${state.name} becomes the new state, so it can be corrected and released again.`} />
      )}
    </>
  );
}

/** Someone asked to go back: an approver decides, whoever prepares states can withdraw it. */
function GoingBack({ state, request, before }: { state: HubState; request: S["ReturnNote"]; before: string }) {
  const { mayPrepare, mayDecide } = useHubAccess();
  const [refusing, setRefusing] = useState(false);
  const approve = useStep(() => approveGoingBack(state.state_id));
  const withdraw = useStep(() => withdrawGoingBack(state.state_id));
  const busy = approve.isPending || withdraw.isPending;
  const decides = mayDecide(request.by);
  const refused = approve.error ?? withdraw.error;
  const inTheWay = state.error ? `Later changes are in the way: ${state.error}.` : refused && refusalOf(refused);
  const impossible = !!inTheWay && neverGoesBack(inTheWay);
  return (
    <div className="dr-status" data-box={decides ? "decision" : undefined}>
      <div>
        <h2>{`Going back to ${before} waits for a decision`}</h2>
        <p>{`Asked by ${request.by}, ${when(request.at)}: “${request.reason}”`}</p>
      </div>
      <span className="wg-actions">
        {decides && !impossible && <button type="button" className="btn-primary" disabled={busy} aria-busy={approve.isPending} onClick={() => approve.mutate()}>Go back</button>}
        {decides && <button type="button" disabled={busy} onClick={() => setRefusing(true)}>Refuse</button>}
        {mayPrepare && <button type="button" disabled={busy} aria-busy={withdraw.isPending} onClick={() => withdraw.mutate()}>Withdraw</button>}
      </span>
      {inTheWay && <p className="error-text" role="alert">{impossible ? "Going back is not possible any more. Load the right files and release them as a new state." : <>{inTheWay} {state.error && <a href="#/securityMaster">Open the changes</a>}</>}</p>}
      {refusing && <ReasonPanel title="Refuse to go back" explanation={`${state.name} stays in use.`} action="Refuse" onSend={(reason) => refuseGoingBack(state.state_id, reason)} onClose={() => setRefusing(false)} />}
    </div>
  );
}

function Loads({ loads }: { loads: S["HubLoad"][] }) {
  const { shown, search } = useListSearch(loads, (load) => `${load.name} ${load.file_name ?? ""}`, "Search files");
  return (
    <Section title="Files">
      {search}
      <div className="table-wrap">
        <table className="data-table pf-table pf-figures">
          <thead><tr><th>Data</th><th>As of</th><th>File</th><th className="r">Rows</th><th>Loaded by</th></tr></thead>
          <tbody>
            {shown.map((load) => (
              <tr key={load.load_id}>
                <td><a href={`#/feeds/loads/${encodeURIComponent(load.load_id)}`}>{load.name}</a></td>
                <td>{load.as_of ? dayText(load.as_of) : "–"}</td>
                <td>{load.file_name ?? "–"}</td>
                <td className="r">{formatCount(load.rows)}</td>
                <td>{load.loaded_by ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}
