import { useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { WorkButton } from "../../../../components/WorkButton";
import { errorDetail, voteKeys, votesApi } from "../votes";
import type { Evaluations } from "./api";
import { Direction } from "./ui";

// The bar of unsaved changes: how many rules changed, how many recommendations change on the researched meetings, Discard and Save version.

type Props = { rules: number; effect: Evaluations | undefined; failed: unknown; saving: boolean; saveError: unknown; onDiscard: () => void; onSave: () => Promise<unknown> };

export function ChangeBar({ rules, effect, failed, saving, saveError, onDiscard, onSave }: Props) {
  const [open, setOpen] = useState(false);
  const moved = effect?.changed;
  return (
    <div className="pe-bar" role="status">
      <div className="pe-bar-head">
        <span><Icon name="Alert" />{rules} {rules === 1 ? "rule" : "rules"} changed{moved === undefined ? "" : `, ${moved} ${moved === 1 ? "recommendation changes" : "recommendations change"}`}</span>
        {!!moved && <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"}</button>}
        <span className="pd-dockrow pe-bar-actions">
          <button type="button" className="secondary" disabled={saving} onClick={onDiscard}><Icon name="Undo" />Discard</button>
          <WorkButton onClick={onSave} disabled={saving}><Icon name="Save" />Save version</WorkButton>
        </span>
      </div>
      {failed != null && <p className="error-text" role="alert">{errorDetail(failed)}</p>}
      {saveError != null && <p className="error-text" role="alert">{errorDetail(saveError)}</p>}
      {open && effect && <Moved effect={effect} />}
    </div>
  );
}

function Moved({ effect }: { effect: Evaluations }) {
  const meetings = effect.meetings.filter((m) => m.items.some((i) => i.baseline_direction && i.baseline_direction !== i.direction)).slice(0, 10);
  const details = useQueries({ queries: meetings.map((m) => ({ queryKey: voteKeys.meeting(m.meeting_id), queryFn: () => votesApi.meeting(m.meeting_id) })) });
  return (
    <ul className="pe-moved scroll-box">
      {meetings.flatMap((m, k) => m.items.filter((i) => i.baseline_direction && i.baseline_direction !== i.direction).map((i) => {
        const d = details[k]?.data;
        const item = d?.items.find((x) => x.item_id === i.item_id);
        return (
          <li key={i.item_id}>
            <span>{d?.company_name ?? m.meeting_id}{item ? `, item ${item.item_number ?? ""} ${item.director_name ?? item.description ?? ""}` : ""}</span>
            <Direction value={i.baseline_direction ?? ""} /><span className="pd-quiet">now</span><Direction value={i.direction} />
          </li>
        );
      }))}
    </ul>
  );
}
