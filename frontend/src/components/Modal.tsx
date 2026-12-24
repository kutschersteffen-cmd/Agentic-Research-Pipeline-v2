import { useEffect, useRef, type ReactNode, type SyntheticEvent } from "react";

/** A native modal <dialog>: showModal() supplies the focus trap, inert
 * background, Escape-to-close and focus return. Clicking the backdrop also
 * closes it -- the dialog itself has no padding, so a click whose target is
 * the dialog element can only have landed on the backdrop. */
export function Modal({ title, onClose, children, compact = false, noClose = false, tools, onAskClose }: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  compact?: boolean;
  /** The dialog has its own cancel button, so the header link would be a second way out saying the same thing. Esc still closes. */
  noClose?: boolean;
  /** Stands in the header, before `Close`. */
  tools?: ReactNode;
  /** Runs instead of every close (link, backdrop, Esc): the caller may ask first, then takes the dialog away itself. */
  onAskClose?: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const pressedInside = useRef(false); // text selected in the dialog may end beside it: no click on the backdrop
  // Every close goes through dialog.close() so the browser returns focus to
  // the opener; the resulting close event is what calls onClose.
  const close = () => (onAskClose ? onAskClose() : ref.current?.close());
  /** Esc on a dialog that asks first. The key is stopped itself: a browser lets a page refuse only the first `cancel`. */
  const askOnEsc = (e: SyntheticEvent) => {
    if (!onAskClose || e.defaultPrevented) return;
    e.preventDefault();
    close();
  };

  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);

  return (
    <dialog ref={ref} className={compact ? "modal-panel modal-compact" : "modal-panel"} aria-label={title} onClose={onClose} onCancel={askOnEsc} onKeyDown={(e) => { if (e.key === "Escape") askOnEsc(e); }}
      onPointerDown={(e) => { pressedInside.current = e.target !== e.currentTarget; }} onClick={(e) => e.target === e.currentTarget && !pressedInside.current && close()}
    >
      <div className="modal-body">
        <div className="modal-header">
          <h3>{title}</h3>
          {tools}
          {!noClose && (
            <button className="link-button" onClick={close}>
              Close
            </button>
          )}
        </div>
        {children}
      </div>
    </dialog>
  );
}
