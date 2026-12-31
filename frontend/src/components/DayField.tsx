import { useEffect, useRef, useState } from "react";
import { dayText, parseDay } from "../lib/day";
import { Icon } from "./Icon";

const DAY_HELP = "Write the date as 31 Dec 2026.";
const AFTER_TODAY = "The date cannot be after today.";
const BEFORE_TOMORROW = "The date must be after today.";

/** The form of Log contact. Its date stands above the form, and is part of it for the browser's check. */
export const LOG_FORM = "log-contact-form";

type Props = {
  id?: string;
  form?: string;
  /** For a form that is read by its field names: the day is sent under it as `YYYY-MM-DD`. */
  name?: string;
  value?: string;
  /** On every change that leaves a day or an empty field. */
  onChange?: (iso: string) => void;
  /** For a field that saves by itself: on leaving it, Enter or a picked day, and only for another day than the stored one. */
  onSave?: (iso: string) => void;
  /** For a place that sends without the browser's check of its form: a text that is no day then counts as empty. */
  noDayIsEmpty?: boolean;
  required?: boolean;
  disabled?: boolean;
  /** Tomorrow. */
  min?: string;
  /** Today. */
  max?: string;
  "aria-label"?: string;
};

function problemOf(text: string, min?: string, max?: string): string {
  if (!text.trim()) return "";
  const iso = parseDay(text);
  if (iso === null) return DAY_HELP;
  if (max && iso > max) return AFTER_TODAY;
  return min && iso < min ? BEFORE_TOMORROW : "";
}

/** A day typed as text (`31 Dec 2026`, also `31.12.2026` and `2026-12-31`), with a button for the browser's calendar. `value`, `onChange` and
 * `onSave` are `YYYY-MM-DD`. A text that is no day, or a day outside `min` and `max`, stays as typed and keeps the form from being sent. */
export function DayField({ id, form, name, value = "", onChange, onSave, noDayIsEmpty, required, disabled, min, max, "aria-label": label }: Props) {
  const [text, setText] = useState(dayText(value));
  const [shown, setShown] = useState(false);
  const [seen, setSeen] = useState(value);
  const input = useRef<HTMLInputElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const saving = useRef<string | null>(null); // the day just handed to onSave, so that Enter and then leaving save once
  const iso = parseDay(text);
  if (value !== seen) { // set from outside
    setSeen(value);
    const ownEmpty = noDayIsEmpty && value === "" && iso === null;
    if (iso !== value && !ownEmpty) setText(dayText(value));
  }
  const problem = problemOf(text, min, max);
  useEffect(() => input.current?.setCustomValidity(problem), [problem]);
  const set = (next: string) => {
    setText(next);
    const day = parseDay(next);
    if (day) onChange?.(day);
    else if (!next.trim() || noDayIsEmpty) onChange?.("");
  };
  const save = (typed: string) => {
    if (!onSave || problemOf(typed, min, max)) return;
    const day = parseDay(typed) ?? "";
    if (day === (saving.current ?? value)) return;
    saving.current = day;
    onSave(day);
  };
  const leave = () => { setShown(true); if (iso) setText(dayText(iso)); save(text); };
  const pick = (day: string) => { if (day) { set(dayText(day)); save(day); } setShown(false); };
  const open = () => { const p = picker.current; if (!p) return; if (typeof p.showPicker === "function") p.showPicker(); else p.click(); };
  return (
    <span className="day-field">
      <input ref={input} id={id} form={form} type="text" data-day="" autoComplete="off" placeholder="Day month year" aria-label={label} aria-invalid={shown && !!problem} required={required} disabled={disabled} value={text}
        onChange={(e) => { set(e.target.value); setShown(false); }}
        onFocus={() => { saving.current = null; }}
        onKeyDown={(e) => { if (onSave && e.key === "Enter") leave(); }}
        onBlur={leave}
        onInvalid={() => setShown(true)} />
      <button type="button" className="day-pick" aria-label="Choose a date" disabled={disabled} onClick={open}><Icon name="Date" /></button>
      <input ref={picker} className="day-native" type="date" name={name} tabIndex={-1} aria-hidden="true" disabled={disabled} min={min} max={max} value={iso ?? ""} onChange={(e) => pick(e.target.value)} />
      {shown && problem && <small className="error-text" role="alert">{problem}</small>}
    </span>
  );
}
