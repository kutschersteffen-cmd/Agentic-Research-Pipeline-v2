import { useState } from "react";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { refusalOf, useStep } from "./api";

/** A step that needs a reason, for example `Send back`. */
export function ReasonPanel({ title, explanation, action, onSend, onClose }: {
  title: string;
  explanation: string;
  /** The words on the button. */
  action: string;
  onSend: (reason: string) => Promise<unknown>;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const send = useStep(() => onSend(reason.trim()), onClose);
  return (
    <SidePanel title={title} tab="Decision" onClose={onClose}>
      <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
        <p>{explanation}</p>
        <label className="wg-field">Reason<textarea rows={4} required value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        <div className="wg-actions">
          <button type="submit" className="wg-done" disabled={!reason.trim() || send.isPending} aria-busy={send.isPending}>{action}</button>
          <button type="button" className="wg-button" onClick={onClose}>Cancel</button>
        </div>
        {send.isError && <p className="error-text" role="alert">{refusalOf(send.error)}</p>}
      </form>
    </SidePanel>
  );
}
