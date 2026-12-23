import { useId, useRef, useState, type KeyboardEvent, type RefObject } from "react";
import type { FieldDefinition } from "../../../types";
import { inFormula, kindOf, matching, piecesOf, readable, type Problem } from "./formulaForm";

/** The start of a field name before the caret: `[gre`. */
const OPEN = /\[([^[\]\n]*)$/;

/** A formula: typing `[` opens a list of fields, and the mistake the server found is underlined with its message below. The text a person
 * sees is a coloured copy in the same place as the text area, whose own text is transparent. `current`: the problem is about this very text. */
export function FormulaText({ label, area: given, placeholder, rows, value, problem, current, fields, onChange, onField }: {
  label: string; area?: RefObject<HTMLTextAreaElement | null>; placeholder?: string; rows: number; value: string; problem: Problem | null; current: boolean; fields: FieldDefinition[];
  onChange: (value: string) => void;
  /** A field was chosen for the name the problem is about. */
  onField: (field: FieldDefinition) => void;
}) {
  const id = useId();
  const own = useRef<HTMLTextAreaElement>(null);
  const area = given ?? own;
  const [typed, setTyped] = useState<string | null>(null); // what stands after `[`, while the list is open
  const [at, setAt] = useState(0);
  const list = typed === null ? [] : matching(typed, fields);

  const look = (el: HTMLTextAreaElement) => { setTyped(OPEN.exec(el.value.slice(0, el.selectionStart))?.[1] ?? null); setAt(0); };
  function take(field: FieldDefinition) {
    const el = area.current!;
    const caret = el.selectionStart;
    const rest = /^[^[\]\n]*\]/.exec(value.slice(caret))?.[0].length ?? 0; // the end of a name that stood there already
    el.setRangeText(inFormula(field, fields), value.lastIndexOf("[", caret - 1), caret + rest, "end");
    onChange(el.value);
    setTyped(null);
    el.focus();
  }
  function onKeyDown(e: KeyboardEvent) {
    if (!list.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") setAt((at + (e.key === "ArrowDown" ? 1 : list.length - 1)) % list.length);
    else if (e.key === "Enter" || e.key === "Tab") take(list[at]);
    else if (e.key === "Escape") setTyped(null);
    else return;
    e.preventDefault();
    e.stopPropagation();
  }
  const isHint = problem?.end === 0; // nothing typed yet is no mistake
  return (
    <div>
      <label className="swb-label" htmlFor={id}>{label}</label>
      <div className="swb-formula">
        <textarea
          id={id} ref={area} rows={rows} value={value} placeholder={placeholder} spellCheck={false} autoCapitalize="off" autoComplete="off"
          aria-invalid={(!!problem && !isHint) || undefined} aria-describedby={`${id}m`}
          aria-controls={list.length ? `${id}l` : undefined} aria-activedescendant={list.length ? `${id}-${at}` : undefined}
          onChange={(e) => { onChange(e.target.value); look(e.target); }} onKeyDown={onKeyDown} onBlur={() => setTyped(null)}
        />
        <pre aria-hidden="true">{piecesOf(value, current ? problem : null).map((p, i) => <span key={i} data-kind={p.kind} data-wrong={p.wrong || undefined}>{p.text}</span>)}{"\n"}</pre>
      </div>
      {list.length > 0 && (
        <ul className="wb-scroll swb-pick" id={`${id}l`} role="listbox" aria-label="Fields">
          {list.map((f, i) => (
            <li key={f.field_id} id={`${id}-${i}`} role="option" aria-selected={i === at} ref={i === at ? (el) => el?.scrollIntoView?.({ block: "nearest" }) : undefined}
              onMouseDown={(e) => e.preventDefault() /* the text area keeps the focus */} onClick={() => take(f)}>
              <span>{f.name}</span><span className="muted">{kindOf(f)}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="swb-mistake" id={`${id}m`} role="status">
        {problem && <span className={isHint ? "muted" : "error-text"}>{problem.message}</span>}
        {problem?.unknown && (
          <select aria-label="Replace with a field" value="" disabled={!current} onChange={(e) => onField(fields.find((f) => f.field_id === e.target.value)!)}>
            <option value="" disabled>Replace with …</option>
            {readable(fields).map((f) => <option key={f.field_id} value={f.field_id}>{inFormula(f, fields) === `[${f.name}]` ? f.name : `${f.name} · ${f.field_id}`}</option>)}
          </select>
        )}
      </div>
    </div>
  );
}
