import { HoldButton } from "../../../components/ui/HoldButton";
import { useState } from "react";
import { when } from "../../../lib/runs";
import { useHubAccess } from "./access";
import { refusalOf, release, retry, sendBack, takeBack, useStep, type HubState } from "./api";
import { dayText } from "./format";
import { LoadedData } from "./LoadedData";
import { ReasonPanel } from "./ReasonPanel";
import { StateComparison } from "./StateComparison";
import { Icon } from "../../../components/Icon";
import { lastError } from "../../../lib/storing";

/** What a sent state is doing, as a title and a sentence. */
function progressOf(state: HubState): [title: string, text: string] {
  const day = dayText(state.effective_on);
  switch (state.status) {
    case "scheduled": return [`Takes effect on ${day}`, "It is released. Until that day everyone sees the state in use."];
    case "applying": return ["The release is running", "Everyone sees the state in use until it is done."];
    case "failed": return ["The release failed", `${state.error ?? "No reason was given."} The state in use has not changed.`];
    default: return ["Waits for release", state.effective_on ? `It is to take effect on ${day}.` : "It takes effect right after the release."];
  }
}

/** A state that was sent: who sent it, and the steps that are open to this person. */
export function WaitingState({ state, next }: { state: HubState; next: HubState | null }) {
  const { mayPrepare, mayDecide } = useHubAccess();
  const [returning, setReturning] = useState(false);
  const id = state.state_id;
  const release_ = useStep(() => release(id));
  const again = useStep(() => retry(id));
  const back = useStep(() => takeBack(id));
  const steps = [release_, again, back];
  const busy = steps.some((step) => step.isPending);
  const refused = lastError(...steps);

  const { status } = state;
  const decides = mayDecide(state.prepared_by) && (status === "waiting" || status === "failed");
  const [title, text] = progressOf(state);
  return (
    <>
      <div className="dr-status" data-status={status} data-box={decides ? "decision" : undefined}>
        <div>
          <h2>{title}</h2>
          <p role="status">{text}</p>
          <p className="muted">{`${state.name}, sent${state.prepared_by ? ` by ${state.prepared_by}` : ""}${state.sent_at ? ` ${when(state.sent_at)}` : ""}.`}</p>
          {state.sent_note && <p>{`“${state.sent_note}”`}</p>}
        </div>
        <span className="wg-actions">
          {decides && status === "waiting" && <HoldButton className="btn-primary" disabled={busy} aria-busy={release_.isPending} onHold={() => release_.mutate()}>Release</HoldButton>}
          {decides && status === "failed" && <button type="button" className="btn-primary" disabled={busy} aria-busy={again.isPending} onClick={() => again.mutate()}><Icon name="Refresh" />Try again</button>}
          {decides && <button type="button" disabled={busy} onClick={() => setReturning(true)}>Send back</button>}
          {mayPrepare && status !== "applying" && <button type="button" disabled={busy} aria-busy={back.isPending} onClick={() => back.mutate()}>Take it back</button>}
        </span>
        {refused && <p className="error-text" role="alert">{refusalOf(refused)}</p>}
      </div>
      {next
        ? <p className="muted">{`${next.name} already collects the next files. It can be sent once this one is released or taken back.`}</p>
        : <p className="muted">New files are collected for the next state until then.</p>}
      <StateComparison state={state} preview />
      <LoadedData loads={state.loads} />
      {returning && (
        <ReasonPanel title="Send back" explanation={`The state goes back to ${state.prepared_by ?? "the person who sent it"}, who can correct it and send it again.`} action="Send back"
          onSend={(reason) => sendBack(id, reason)} onClose={() => setReturning(false)} />
      )}
    </>
  );
}
