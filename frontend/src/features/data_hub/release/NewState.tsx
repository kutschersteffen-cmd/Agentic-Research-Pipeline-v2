import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { EmptyCard } from "../../../components/EmptyCard";
import { dateText, when } from "../../../lib/runs";
import type { S } from "../../../types";
import { useHubAccess } from "./access";
import { overviewQuery, type HubState } from "./api";
import { dayText } from "./format";
import { LoadedData } from "./LoadedData";
import { NotRead } from "./parts";
import { SendPanel } from "./SendPanel";
import { StateComparison } from "./StateComparison";
import { StopPoints } from "./StopPoints";
import { WaitingState } from "./WaitingState";

/** The tab `New state`: the state that waits for release, else the one that still collects. */
export function NewState() {
  const query = useQuery(overviewQuery);
  if (!query.data) return <NotRead read={query} failed="The new state could not be loaded. The data in use has not changed." />;
  const { new: collecting, waiting, in_use: inUse, points } = query.data;
  if (waiting) return <WaitingState state={waiting} next={collecting} />;
  if (collecting) return <CollectingState state={collecting} inUse={inUse} stops={points.filter((point) => point.effect === "stops")} />;
  return <NoNewState inUse={inUse} />;
}

function NoNewState({ inUse }: { inUse: HubState | null }) {
  const { mayPrepare } = useHubAccess();
  if (!inUse) {
    return (
      <EmptyCard title="No new data to release" text="Load a file first. ARP then shows what changes before anyone uses it.">
        {mayPrepare && <a className="button-link btn-primary" href="#/feeds/load/holdings">Load holdings</a>}
      </EmptyCard>
    );
  }
  return (
    <div className="dr-status">
      <div>
        <h2>There is no new state</h2>
        <p>{inUse ? <>In use: {inUse.released_at ? <><a href={`#/release/states/${encodeURIComponent(inUse.state_id)}`}>{inUse.name}</a>{`, released ${dateText(inUse.released_at)}${inUse.released_by ? ` by ${inUse.released_by}` : ""}`}</> : `${inUse.name}, holdings of ${dayText(inUse.as_of)}`}.</> : "Nothing is loaded yet."}</p>
        <GoingBackNote inUse={inUse} />
      </div>
      {mayPrepare && <span className="wg-actions"><a className="button-link btn-primary" href="#/feeds">Load a file</a></span>}
    </div>
  );
}

/** While going back is open, no state can be sent. */
function GoingBackNote({ inUse }: { inUse: HubState | null }) {
  const { mayDecide } = useHubAccess();
  if (!inUse?.going_back) return null;
  return <p data-needs-you={mayDecide(inUse.going_back.by) || undefined}><a href={`#/release/states/${encodeURIComponent(inUse.state_id)}`}>{`${inUse.going_back.by} asked to go back to the state before.`}</a> Until that is decided, no state can be sent.</p>;
}

function CollectingState({ state, inUse, stops }: { state: HubState; inUse: HubState | null; stops: S["HubPoint"][] }) {
  const { mayPrepare } = useHubAccess();
  const [sending, setSending] = useState(false);
  const blocked = stops.length > 0 || !!inUse?.going_back || state.loads.length === 0;
  return (
    <>
      {state.returned && (
        <div className="dr-returned" role="note">
          <h2 data-needs-you={mayPrepare || undefined}>{`${state.returned.by} sent the state back`}</h2>
          <p>{`“${state.returned.reason}”`}</p>
          <p className="muted">{when(state.returned.at)}</p>
        </div>
      )}
      <div className="dr-status">
        <div>
          <h2>{state.name}</h2>
          <p>{inUse ? `Everyone else keeps seeing ${inUse.as_of ? dayText(inUse.as_of) : "the data in use"} until it is released.` : "Nobody else sees it until it is released."}</p>
          <GoingBackNote inUse={inUse} />
        </div>
        {mayPrepare && (
          <span className="wg-actions">
            <button type="button" className="btn-primary" disabled={blocked} onClick={() => setSending(true)}>{state.returned ? "Send again" : "Send for release"}</button>
          </span>
        )}
      </div>
      {stops.length > 0 && <StopPoints points={stops} state={state} mayPrepare={mayPrepare} />}
      <StateComparison state={state} preview />
      <LoadedData loads={state.loads} />
      {sending && !blocked && <SendPanel state={state} onClose={() => setSending(false)} />}
    </>
  );
}
