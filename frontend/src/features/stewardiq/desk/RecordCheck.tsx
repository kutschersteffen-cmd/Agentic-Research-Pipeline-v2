import { detailOf } from "../../../lib/board";
import type { S } from "../../../types";
import { today } from "../../data_hub/companies/stewardshipPage";
import { useFields } from "./useFields";

type Props = { onSave: (check: S["JointCheckIn"]) => void; pending: boolean; error: unknown; save?: string };

/** Who of Legal or Compliance checked it, when and with what result; all three are needed. */
export function RecordCheck({ onSave, pending, error, save = "Record check" }: Props) {
  const { form, bind } = useFields({ checked_by: "", checked_on: today(), note: "" });
  return (
    <form className="dk-inline" onSubmit={(e) => { e.preventDefault(); onSave(form); }}>
      <label className="field-label">Checked by<input required {...bind("checked_by")} /></label>
      <label className="field-label">Checked on<input type="date" required max={today()} {...bind("checked_on")} /></label>
      <label className="field-label dk-grow">Note<input required {...bind("note")} /></label>
      <button type="submit" className="wg-button" disabled={pending} aria-busy={pending}>{save}</button>
      {error ? <p className="error-text" role="alert">{detailOf(error)}</p> : null}
    </form>
  );
}
