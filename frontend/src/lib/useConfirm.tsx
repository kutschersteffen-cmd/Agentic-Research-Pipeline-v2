import { useState, type ReactNode } from "react";
import { Question } from "../components/ui/Modal";

type Asked = { title: string; text: ReactNode; yes: string; no: string };

export const DISCARD: Asked = { title: "Discard your changes?", text: "What you changed here is lost.", yes: "Discard", no: "Keep editing" };

/** The same question for text a person typed. */
export const DISCARD_TYPED: Asked = { ...DISCARD, text: "What you typed here is lost." };

export const openUnsaved = (title: string): Asked => ({ title: "Open without saving?", text: `Your changes to “${title}” are not saved yet.`, yes: "Open without saving", no: "Cancel" });

/** A question before a step that loses something, in the app's own dialog (never `window.confirm`). `ask(question, then)` opens it and
 * runs `then` on yes. Returns the dialog to render. */
export function useConfirm() {
  const [asked, setAsked] = useState<{ question: Asked; then: () => void } | null>(null);
  const close = () => setAsked(null);
  const dialog = asked && (
    <Question title={asked.question.title} onNo={close} foot={(
      <>
        <button type="button" className="secondary" onClick={close}>{asked.question.no}</button>
        <button type="button" onClick={() => { close(); asked.then(); }}>{asked.question.yes}</button>
      </>
    )}>
      <p className="muted">{asked.question.text}</p>
    </Question>
  );
  return { ask: (question: Asked, then: () => void) => setAsked({ question, then }), dialog };
}
