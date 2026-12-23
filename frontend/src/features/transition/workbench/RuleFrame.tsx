import type { ReactNode } from "react";

export interface FrameProps {
  /** `Add rule` for a new rule, `Save` for one that is changed. */
  submit: string;
  /** The rule can be stored as it is. */
  ready: boolean;
  busy: boolean;
  error: string | null;
  onSubmit: () => void;
  onCancel: () => void;
  /** Missing for a new rule. */
  onDelete?: () => void;
  children: ReactNode;
}

/** The form around the inputs of a rule: what the server refused, and the buttons that store it, leave it or delete it. */
export function RuleFrame({ submit, ready, busy, error, onSubmit, onCancel, onDelete, children }: FrameProps) {
  return (
    <form className="swb-form" noValidate onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
      <fieldset className="swb-inputs" disabled={busy}>{children}</fieldset>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="toolbar">
        <button type="submit" disabled={busy || !ready} aria-busy={busy}>{submit}</button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>Cancel</button>
        {onDelete && <button type="button" className="link-button swb-delete" disabled={busy} onClick={onDelete}>Delete rule</button>}
      </div>
    </form>
  );
}
