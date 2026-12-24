import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { setObjective } from "./api";
import { useStewardshipChanged } from "./companyQueries";
import type { ThemeWithoutObjective } from "./stewardshipPage";
import "./companyPanel.css";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";

type Props = { companyId: string; line: ThemeWithoutObjective; onClose: () => void };

/** The form behind `Set objective` (spec company-stewardship-page, slice 2): the first objective on one theme. */
export function SetObjective({ companyId, line, onClose }: Props) {
  const [description, setDescription] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [measuredBy, setMeasuredBy] = useState("");
  const [nextStep, setNextStep] = useState("");
  const [due, setDue] = useState("");
  const changed = useStewardshipChanged(companyId);
  const save = useMutation({
    mutationFn: () => setObjective(companyId, {
      theme: line.theme, engagement_id: line.engagementId, description, target_date: targetDate,
      measured_by: measuredBy || null, next_step: nextStep || null, next_step_due: due || null,
    }),
    onSuccess: async () => { await changed(); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <form className="co-form" onSubmit={submit}>
      <label className="field-label">Theme<input readOnly value={line.theme} /></label>
      <label className="field-label">Objective<textarea required rows={3} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
      <label className="field-label">Target date<input required type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} /></label>
      <label className="field-label">Measured by<input value={measuredBy} onChange={(e) => setMeasuredBy(e.target.value)} /></label>
      <label className="field-label">Next step<input required={!!due} value={nextStep} onChange={(e) => setNextStep(e.target.value)} /></label>
      <label className="field-label">Due<input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></label>
      {save.isError && <p className="error-text" role="alert">{apiMessage(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </form>
  );
}
