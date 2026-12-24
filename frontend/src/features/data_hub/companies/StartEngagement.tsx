import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { S } from "../../../types";
import { startEngagement } from "./api";
import { useStewardship, useStewardshipChanged } from "./companyQueries";
import { againstReason } from "./companyStewardship";
import "./companyPanel.css";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";

type Severity = S["IssueSeverity"];
const PRIORITIES: [Severity, string][] = [["low", "Low"], ["medium", "Medium"], ["high", "High"]];

type Props = { companyId: string; onStarted: (engagementId: string) => void; onCancel: () => void };

function EngagementForm({ companyId, suggested, onStarted, onCancel }: Props & { suggested: string }) {
  const [theme, setTheme] = useState("");
  const [reason, setReason] = useState(suggested);
  const [severity, setSeverity] = useState<Severity>("medium");
  const changed = useStewardshipChanged(companyId);
  const start = useMutation({
    mutationFn: () => startEngagement(companyId, { theme, reason, severity }),
    onSuccess: async ({ engagement_id }) => {
      await changed();
      onStarted(engagement_id);
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); start.mutate(); };
  return (
    <form className="co-form" onSubmit={submit}>
      <label className="field-label">Theme<input required pattern=".*\S.*" value={theme} onChange={(e) => setTheme(e.target.value)} /></label>
      <label className="field-label">Reason<textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <fieldset>
        <legend>Priority</legend>
        {PRIORITIES.map(([id, label]) => <label key={id}><input type="radio" name="priority" checked={severity === id} onChange={() => setSeverity(id)} />{label}</label>)}
      </fieldset>
      <p className="muted">Opens in StewardIQ at the stage Identified. Nothing is sent to the company.</p>
      {start.isError && <p className="error-text" role="alert">{apiMessage(start.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={start.isPending} aria-busy={start.isPending}><Icon name="Start" />Start engagement</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

/** The form behind `Start engagement` (spec company-page, slice 4). It waits for the votes, which suggest the reason. */
export function StartEngagement(props: Props) {
  const { meetings } = useStewardship(props.companyId);
  if (meetings.isPending) return <p className="muted loading" role="status">Loading…</p>;
  return <EngagementForm {...props} suggested={againstReason(meetings.data ?? [])} />;
}
