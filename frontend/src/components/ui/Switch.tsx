import "./ui.css";

/** On or off, at once. */
export function Switch({ on, label, disabled, onChange }: { on: boolean; label: string; disabled?: boolean; onChange: (on: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} title={label} disabled={disabled} className="ui-switch" onClick={() => onChange(!on)}>
      <span aria-hidden="true" />
    </button>
  );
}
