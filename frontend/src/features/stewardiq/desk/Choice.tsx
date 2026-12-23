import { useId } from "react";

type Props<T extends string> = {
  label: string; options: Partial<Record<T, string>>; value: T | null; onChange: (value: T) => void;
  /** A line under an option, apart from its label, so that the option keeps its short name. */
  notes?: Partial<Record<T, string>>;
};

/** One of a few, all in view, beside its label like the other fields of the desk's forms. */
export function Choice<T extends string>({ label, options, value, onChange, notes = {} }: Props<T>) {
  const name = useId();
  return (
    <div className="dk-row" role="radiogroup" aria-labelledby={name}>
      <span id={name}>{label}</span>
      <div className="dk-choice">
        {(Object.keys(options) as T[]).map((id) => (
          <div key={id}><label><input type="radio" name={name} required checked={id === value} onChange={() => onChange(id)} />{options[id]}</label>{notes[id] && <small>{notes[id]}</small>}</div>
        ))}
      </div>
    </div>
  );
}
