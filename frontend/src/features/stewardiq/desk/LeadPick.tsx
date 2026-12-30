import { useEffect, useRef, useState } from "react";
import { Select } from "../../../components/ui/Select";
import { detailOf } from "../../../lib/board";
import { actions, useEngagementChange } from "./engagementApi";
import type { Row } from "./engagements";

const NOBODY = "";

/** Who leads an engagement, changed where it is read. The record keeps it as a hand-over. `leads` are the names the open engagements know.
 * `onRefusedLater`: the change was refused when this was not on screen any more, so its own message is gone. */
export function LeadPick({ row, leads, quiet, onChanged, onRefusedLater }: { row: Row; leads: string[]; quiet?: boolean; onChanged?: (before: string, now: string) => void; onRefusedLater?: (why: string) => void }) {
  const save = useEngagementChange();
  const [sent, setSent] = useState<{ from: string; to: string } | null>(null);
  const shown = useRef(false);
  useEffect(() => {
    shown.current = true;
    return () => { shown.current = false; };
  }, []);
  const lead = row.lead || NOBODY;
  if (sent && sent.from !== lead) setSent(null); // the row has its new lead; until then the picked name stands, or the old one shows for a moment
  const pick = (to: string) => {
    if (!to || to === lead) return;
    setSent({ from: lead, to });
    // Told from here, not from the mutation: a row that leaves a filtered list with its new lead takes the mutation's callbacks with it.
    const send = () => actions.handOver(row.engagement_id, { lead: to, note: null }).then((page) => { onChanged?.(lead, to); return page; }, (err: unknown) => {
      if (!shown.current) onRefusedLater?.(detailOf(err));
      throw err;
    });
    save.mutate(send, { onError: () => setSent(null) });
  };
  const options = [...(lead ? [] : [{ value: NOBODY, label: "—", disabled: true }]), ...[...new Set([...leads, ...(lead ? [lead] : [])])].sort().map((name) => ({ value: name, label: name }))];
  return (
    <>
      <Select name={`Lead of ${row.company}`} quiet={quiet} value={sent?.to ?? lead} options={options} busy={save.isPending} onChange={pick} />
      {save.isError && <small className="error-text" role="alert">{detailOf(save.error)}</small>}
    </>
  );
}
