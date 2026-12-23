import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { useListChange } from "./api";
import type { Listed } from "./engagementList";

type Props = { year: number; company: Listed; onDone: () => void };

/** `Take off list` asks for the reason in place. */
export function TakeOff({ year, company, onDone }: Props) {
  const [reason, setReason] = useState<string | null>(null);
  const remove = useListChange(year);
  if (reason === null) return <button type="button" className="secondary" onClick={() => setReason("")}>Take off list</button>;
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); remove.mutate({ kind: "remove", company: company.company_uuid, reason }, { onSuccess: onDone }); }}>
      <label className="field-label">Why it comes off the list<input autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      {remove.isError && <p className="error-text" role="alert">{detailOf(remove.error)}</p>}
      <div className="row-actions">
        <button type="submit" className="btn-primary" disabled={!reason.trim() || remove.isPending} aria-busy={remove.isPending}>Take off</button>
        <button type="button" className="secondary" onClick={() => setReason(null)}>Cancel</button>
      </div>
    </form>
  );
}
