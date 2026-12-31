import "./ui.css";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { AlertDialog } from "@base-ui/react/alert-dialog";
import { Dialog } from "@base-ui/react/dialog";
import { Icon } from "../Icon";
import { useLayer } from "./layer";

type Content = {
  title: string;
  children: ReactNode;
  /** The buttons, in a grey band at the end: `Cancel` first, the main button last. */
  foot?: ReactNode;
};

/** Once the window is gone, what had the focus before gets it back, unless the page gave it to something else. */
function useFocusBack() {
  const [opener] = useState(() => document.activeElement);
  useEffect(() => {
    // Opened by a button of a window that this one replaces: that one has just given the focus back to its own button, so this one does the same.
    const back = opener?.isConnected ? opener : document.activeElement;
    return () => {
      if (document.activeElement === document.body && back instanceof HTMLElement) back.focus({ preventScroll: true });
    };
  }, [opener]);
}

/** What a window and a question share: Base UI has the same parts for both, only their `Root` differs. */
function Panel({ title, compact, wide, soft, tools, foot, x, children }: Content & { compact?: boolean; wide?: boolean; soft?: boolean; tools?: ReactNode; x?: ReactNode }) {
  const { place, portal } = useLayer();
  useFocusBack();
  return (
    <>
      {place}
      <Dialog.Portal {...portal}>
        <Dialog.Backdrop className="modal-back" data-soft={soft} onMouseDown={(e) => e.preventDefault() /* else the page behind takes the focus */} />
        <Dialog.Popup className={compact ? "modal-panel modal-compact" : wide ? "modal-panel modal-wide" : "modal-panel"} data-soft={soft} aria-label={title} aria-modal="true" finalFocus={false}>
          <div className="modal-header"><h3>{title}</h3>{tools}</div>
          {children}
          {foot && <div className="modal-foot">{foot}</div>}
          {x}
        </Dialog.Popup>
      </Dialog.Portal>
    </>
  );
}

/** A window over the page. The focus stays inside and returns to the button that opened it. */
export function Modal({ onClose, onAskClose, soft, children, ...panel }: Content & {
  onClose: () => void;
  compact?: boolean;
  /** Nearly the whole page, for a window with tables and a side. */
  wide?: boolean;
  /** Rises gently and fades out again: `onClose` runs once it is gone. */
  soft?: boolean;
  /** Stands in the header, before the X. */
  tools?: ReactNode;
  /** Runs instead of every close (X, a press outside, Escape): the caller may ask first, then takes the window away itself. */
  onAskClose?: () => void;
}) {
  const [open, setOpen] = useState(true);
  const listOpen = useRef(false); // when the press began: a press beside the window first closes the list that is open in it
  useEffect(() => {
    const look = () => { listOpen.current = !!document.querySelector(".modal-panel .ui-pop[data-open]"); };
    window.addEventListener("pointerdown", look, true);
    return () => window.removeEventListener("pointerdown", look, true);
  }, []);
  return (
    <Dialog.Root open={open} onOpenChangeComplete={(now) => { if (!now) onClose(); }} onOpenChange={(_open, { event, reason, cancel }) => {
      if (event.defaultPrevented) return cancel(); // a field in the window used this Escape
      if (reason === "outside-press" && listOpen.current) return cancel();
      if (!onAskClose) return soft ? setOpen(false) : onClose();
      cancel();
      event.preventDefault(); // used up: nothing below the window answers it
      onAskClose();
    }}>
      <Panel {...panel} soft={soft || undefined} x={<Dialog.Close className="modal-x" aria-label="Close"><Icon name="Reject" /></Dialog.Close>}>
        <div className="modal-body">{children}</div>
      </Panel>
    </Dialog.Root>
  );
}

/** A question: it has no X, a press outside leaves it open, and Escape means no. */
export function Question({ title, onNo, children, foot }: Content & { onNo: () => void }) {
  return (
    <AlertDialog.Root open onOpenChange={onNo}>
      <Panel compact title={title} foot={foot}>
        <AlertDialog.Description className="modal-body" render={<div />}>{children}</AlertDialog.Description>
      </Panel>
    </AlertDialog.Root>
  );
}
