import { cloneElement, createContext, useContext, useEffect, useId, useRef, type ReactElement, type ReactNode } from "react";
import { NoAnswer, useNoAnswer } from "../../../components/NoAnswer";
import { detailOf } from "../../../lib/board";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { useTypedWork } from "../../../lib/useTypedWork";

/** `list`: where a person sees whether the form was stored, for the case that the save gets no answer. `sending`: the save's own pending state, when `pending` also holds back the button for another reason (a missing choice). `refused`: the save was refused with a message that the page shows itself, so the text is still unsaved. */
type Props = { title: string; save?: string; list: string; sending?: boolean; refused?: boolean; onSave: () => void; onCancel: () => void; pending: boolean; error: unknown; children: ReactNode };

/** Runs a step that would lose what the person typed in the form around it, after the question. */
export const LoseWork = createContext<((then: () => void) => void) | null>(null);

/** A page that holds its own question (Log contact): the forms inside it do not ask a second time, and hand it their Cancel and their save. */
export const AsksItself = createContext<{ release: () => void; hold: () => void } | null>(null);

/** The button of a form that swaps the company for another one; it asks first when text would be lost. */
export function ChooseAnother({ onChoose }: { onChoose: () => void }) {
  const lose = useContext(LoseWork);
  return <button type="button" className="link-button" onClick={() => (lose ? lose(onChoose) : onChoose())}>Choose another</button>;
}

/** A form in the place of the page's content: the labels stand left of their fields, the browser asks for what is missing. Leaving it by
 * another address asks first once a text or number field differs from how the form opened; Cancel and a saved form do not ask. */
export function DeskForm({ title, save, list, sending, refused, onSave, onCancel, pending, error, children }: Props) {
  const form = useRef<HTMLFormElement>(null);
  const { typed, typedIn } = useTypedWork(form);
  const outer = useContext(AsksItself);
  const mine = useLeaveQuestion(typed && !outer, () => {});
  const { release, hold } = outer ?? mine;
  const own = sending ?? pending;
  const { late, press } = useNoAnswer(own);
  const wasSending = useRef(false);
  useEffect(() => {
    if (late) { hold(); return; } // no answer yet: the text may not be stored, so leaving asks
    if (own) { wasSending.current = true; return; }
    if (!wasSending.current) return;
    wasSending.current = false;
    if (error || refused) hold(); // a refused save keeps the text, so leaving asks again
    else release(); // an answered save that went on: the move that follows it needs no question
  }, [own, late, error, refused, hold, release]);
  return (
    <LoseWork.Provider value={(then) => (typedIn("form") ? mine.ask(then) : then())}>
      <form ref={form} className="dk-add" onChange={hold} onSubmit={(e) => { e.preventDefault(); press(); onSave(); }}>
        <h2>{title}</h2>
        {children}
        {error ? <p className="error-text" role="alert">{detailOf(error)}</p> : null}
        {late && <NoAnswer list={list} />}
        <div className="dk-actions">
          {save && <button type="submit" className="btn-primary" disabled={pending && !late} aria-busy={own && !late}>{late && save === "Save" ? "Save again" : save}</button>}
          <button type="button" className="wg-button" onClick={() => { release(); onCancel(); }}>Cancel</button>
        </div>
      </form>
      {mine.question}
    </LoseWork.Provider>
  );
}

/** One labelled field of such a form. The note stands apart from the label, so that the field keeps its short name. */
export function Field({ label, note, children }: { label: string; note?: string; children: ReactElement<{ id?: string }> }) {
  const id = useId();
  return <div className="dk-row"><label htmlFor={id}>{label}</label><div className="dk-field">{cloneElement(children, { id })}{note && <small>{note}</small>}</div></div>;
}
