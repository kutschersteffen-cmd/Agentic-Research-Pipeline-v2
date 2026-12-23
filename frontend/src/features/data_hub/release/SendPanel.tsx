import { useState } from "react";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { useHubAccess } from "./access";
import { refusalOf, sendState, useStep, type HubState } from "./api";

/** Tomorrow as `YYYY-MM-DD`: the server counts days in UTC. */
const tomorrow = () => new Date(Date.now() + 24 * 3600 * 1000).toISOString().slice(0, 10);

/** `Send for release`: when the state takes effect, and a note for the approver. */
export function SendPanel({ state, onClose }: { state: HubState; onClose: () => void }) {
  const { decidesAlone } = useHubAccess();
  const [onDate, setOnDate] = useState(false);
  const [day, setDay] = useState("");
  const [note, setNote] = useState("");
  const send = useStep(() => sendState(state.state_id, { note: note.trim() || null, effective_on: onDate ? day : null }), onClose);
  return (
    <SidePanel title="Send for release" tab="Release" onClose={onClose}>
      <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
        <p>{decidesAlone ? "You find it in your Inbox and release it there." : "Every approver finds it in the Inbox. You prepared this state, so someone else releases it."}</p>
        <label className="wg-field">Takes effect
          <select value={onDate ? "date" : "now"} onChange={(e) => setOnDate(e.target.value === "date")}>
            <option value="now">Right after the release</option>
            <option value="date">On a date</option>
          </select>
        </label>
        {onDate && <label className="wg-field">Date<input type="date" required min={tomorrow()} value={day} onChange={(e) => setDay(e.target.value)} /></label>}
        <label className="wg-field">Note (optional)<textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <div className="wg-actions">
          <button type="submit" className="wg-done" disabled={send.isPending} aria-busy={send.isPending}>Send</button>
          <button type="button" className="wg-button" onClick={onClose}>Cancel</button>
        </div>
        {send.isError && <p className="error-text" role="alert">{refusalOf(send.error)}</p>}
      </form>
    </SidePanel>
  );
}
