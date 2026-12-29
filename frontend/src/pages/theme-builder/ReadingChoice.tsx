import { useState } from "react";

/** Whether a run also reads revenue share, risks and opportunities. One value, ticked at the start; it becomes a profile setting
 * later, so only this hook has to learn where the value comes from. */
export const useReadingChoice = () => useState(true);

export function ReadingChoice({ value, onChange, disabled }: { value: boolean; onChange: (next: boolean) => void; disabled: boolean }) {
  return (
    <label className="tb-check">
      <input type="checkbox" checked={value} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>Also read revenue share, risks and opportunities<small>Two more model calls for each company in the theme.</small></span>
    </label>
  );
}
