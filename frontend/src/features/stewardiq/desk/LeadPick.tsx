import { useState } from "react";
import { Select } from "../../../components/ui/Select";
import { detailOf } from "../../../lib/board";
import { actions, useEngagementChange } from "./engagementApi";
import type { Row } from "./engagements";

const NOBODY = "";

/** Who leads an engagement, changed where it is read. The record keeps it as a hand-over. `leads` are the names the open engagements know. */
export function LeadPick({ row, leads, quiet, onChanged }: { row: Row; leads: string[]; quiet?: boolean; onChanged?: (before: string, now: string) => void }) {
  const save = useEngagementChange(row.engagement_id);
  const [sent, setSent] = useState<string | null>(null);
  const lead = row.lead || NOBODY;
  const pick = (to: string) => {
    if (!to || to === lead) return;
    setSent(to);
    save.mutate(() => actions.handOver(row.engagement_id, { lead: to, note: null }), { onSuccess: () => onChanged?.(lead, to), onSettled: () => setSent(null) });
  };
  const options = [...(lead ? [] : [{ value: NOBODY, label: "—", disabled: true }]), ...[...new Set([...leads, ...(lead ? [lead] : [])])].sort().map((name) => ({ value: name, label: name }))];
  return (
    <>
      <Select name={`Lead of ${row.company}`} quiet={quiet} value={sent ?? lead} options={options} disabled={save.isPending} onChange={pick} />
      {save.isError && <small className="error-text" role="alert">{detailOf(save.error)}</small>}
    </>
  );
}
