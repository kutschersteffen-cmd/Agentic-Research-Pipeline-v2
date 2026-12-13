import { useId, type ReactNode } from "react";

/** A label beside its control (`htmlFor`), not around it, so the control's accessible name is exactly the label text. */
export function Labeled({ label, children }: { label: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="field-label">
      <label htmlFor={id}>{label}</label>
      {children(id)}
    </div>
  );
}
