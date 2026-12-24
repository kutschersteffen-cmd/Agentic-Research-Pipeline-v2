import { useState } from "react";
import { Modal } from "../components/Modal";

type Question = { title: string; text: string; yes: string; no: string };

export const DISCARD: Question = { title: "Discard your changes?", text: "What you changed since the last save is lost.", yes: "Discard", no: "Keep editing" };

/** A question before a step that loses something, in the app's own dialog (never `window.confirm`). `ask(question, then)` opens it and
 * runs `then` on yes. Returns the dialog to render. */
export function useConfirm() {
  const [asked, setAsked] = useState<{ question: Question; then: () => void } | null>(null);
  const close = () => setAsked(null);
  const dialog = asked && (
    <Modal title={asked.question.title} compact noClose onClose={close}>
      <p className="muted">{asked.question.text}</p>
      <div className="toolbar">
        <button type="button" onClick={() => { close(); asked.then(); }}>{asked.question.yes}</button>
        <button type="button" className="secondary" onClick={close}>{asked.question.no}</button>
      </div>
    </Modal>
  );
  return { ask: (question: Question, then: () => void) => setAsked({ question, then }), dialog };
}
