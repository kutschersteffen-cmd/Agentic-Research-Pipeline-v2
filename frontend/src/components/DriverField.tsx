import { cloneElement, useId, type ReactElement } from "react";

/** A form field whose label sits beside the control, not around it: a control inside its label would put its option
 * texts into the label's accessible name (a `Target type` select with the option `node` would also answer to `Node`). */
export function Field({ label, wide = false, children }: { label: string; wide?: boolean; children: ReactElement<{ id?: string }> }) {
  const id = useId();
  return (
    <div className={wide ? "drv-field drv-wide" : "drv-field"}>
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id })}
    </div>
  );
}
