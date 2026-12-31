import { useEffect, useRef, useState } from "react";
import { dayText, parseDay } from "../lib/day";
import { Icon } from "./Icon";

const DAY_HELP = "Write the date as 31 Dec 2026.";
const AFTER_TODAY = "The date cannot be after today.";

/** The form of Log contact. Its date stands above the form, and is part of it for the browser's check. */
export const LOG_FORM = "log-contact-form";

type Props = { id?: string; form?: string; value: string; onChange: (iso: string) => void; required?: boolean; max?: string; "aria-label"?: string };

/** A day typed as text (`31 Dec 2026`, also `31.12.2026` and `2026-12-31`), with a button for the browser's calendar. `value` and `onChange` are
 * `YYYY-MM-DD`. A text that is no day stays as typed and keeps the form from being sent; `max` is today and no later day is taken. */
export function DayField({ id, form, value, onChange, required, max, "aria-label": label }: Props) {
  const [text, setText] = useState(dayText(value));
  const [shown, setShown] = useState(false);
  const [seen, setSeen] = useState(value);
  const input = useRef<HTMLInputElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  if (value !== seen) { // set from outside
    setSeen(value);
    if (parseDay(text) !== value) setText(dayText(value));
  }
  const iso = parseDay(text);
  const problem = text.trim() === "" ? "" : iso === null ? DAY_HELP : max && iso > max ? AFTER_TODAY : "";
  useEffect(() => input.current?.setCustomValidity(problem), [problem]);
  const set = (next: string) => { setText(next); const day = parseDay(next); if (day) onChange(day); else if (!next.trim()) onChange(""); };
  const open = () => { const p = picker.current; if (!p) return; if (typeof p.showPicker === "function") p.showPicker(); else p.click(); };
  return (
    <span className="day-field">
      <input ref={input} id={id} form={form} type="text" data-day="" autoComplete="off" placeholder="Day month year" aria-label={label} aria-invalid={shown && !!problem} required={required} value={text}
        onChange={(e) => { set(e.target.value); setShown(false); }}
        onBlur={() => { setShown(true); if (iso) setText(dayText(iso)); }}
        onInvalid={() => setShown(true)} />
      <button type="button" className="day-pick" aria-label="Choose a date" onClick={open}><Icon name="Date" /></button>
      <input ref={picker} className="day-native" type="date" tabIndex={-1} aria-hidden="true" max={max} value={iso ?? ""} onChange={(e) => { if (e.target.value) set(dayText(e.target.value)); setShown(false); }} />
      {shown && problem && <small className="error-text" role="alert">{problem}</small>}
    </span>
  );
}
