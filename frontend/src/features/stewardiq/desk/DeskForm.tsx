import { cloneElement, useId, type ReactElement, type ReactNode } from "react";
import { detailOf } from "../../../lib/board";

type Props = { title: string; save?: string; onSave: () => void; onCancel: () => void; pending: boolean; error: unknown; children: ReactNode };

/** A form in the place of the page's content: the labels stand left of their fields, the browser asks for what is missing. */
export function DeskForm({ title, save, onSave, onCancel, pending, error, children }: Props) {
  return (
    <form className="dk-add" onSubmit={(e) => { e.preventDefault(); onSave(); }}>
      <h2>{title}</h2>
      {children}
      {error ? <p className="error-text" role="alert">{detailOf(error)}</p> : null}
      <div className="dk-actions">
        {save && <button type="submit" className="btn-primary" disabled={pending} aria-busy={pending}>{save}</button>}
        <button type="button" className="wg-button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

/** One labelled field of such a form. The note stands apart from the label, so that the field keeps its short name. */
export function Field({ label, note, children }: { label: string; note?: string; children: ReactElement<{ id?: string }> }) {
  const id = useId();
  return <div className="dk-row"><label htmlFor={id}>{label}</label><div className="dk-field">{cloneElement(children, { id })}{note && <small>{note}</small>}</div></div>;
}
