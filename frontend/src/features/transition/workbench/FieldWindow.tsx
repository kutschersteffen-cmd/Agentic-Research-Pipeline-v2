import { useEffect, type ReactNode } from "react";
import { Modal } from "../../../components/Modal";
import { useKeepFocus } from "./useKeepFocus";

/** The window over the list that shows one field: to read it, to change it, or to add one. */
export function FieldWindow({ title, editing, place, onStep, onClose, children }: {
  title: string;
  editing: boolean;
  /** Which field of how many it is; null for a new one. */
  place: { at: number; of: number } | null;
  onStep: (by: 1 | -1) => void;
  /** May ask first: the window stays until the caller takes it away. */
  onClose: () => void;
  children: ReactNode;
}) {
  const pane = useKeepFocus(children); // a button that had the focus may be gone or locked after any change
  useEffect(() => {
    const first = editing ? pane.current?.querySelector<HTMLElement>("input") : null;
    (first ?? pane.current)?.focus({ preventScroll: true });
  }, [editing, pane]);

  const step = (by: 1 | -1, label: string, sign: string, last: boolean) => (
    <button type="button" className="link-button" aria-label={label} title={label} disabled={last} onClick={() => onStep(by)}>{sign}</button>
  );
  return (
    <Modal
      title={title} onAskClose={onClose} onClose={onClose}
      tools={place && (
        <div className="swb-step">
          {step(-1, "Previous field", "‹", place.at === 1)}
          <span>{place.at} of {place.of}</span>
          {step(1, "Next field", "›", place.at === place.of)}
        </div>
      )}
    >
      {/* A new element per field, so each one starts at its top. */}
      <section key={place?.at} className="swb-field" aria-label="Field" ref={pane} tabIndex={-1}>{children}</section>
    </Modal>
  );
}
