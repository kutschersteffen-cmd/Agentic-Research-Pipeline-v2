import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { useFlip } from "../../lib/useFlip";
import { figureNumber, figureValue, hasChart, longDate, missingText, type Figure } from "./answer";

export function FigureTable({ figure: f }: { figure: Figure }) {
  return (
    <table className="ag-table">
      <thead><tr>{f.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
      <tbody>{f.rows.map((r, i) => <tr key={i}><td>{r.name}</td><td className="ag-num">{figureValue(r.value, f.unit)}</td></tr>)}</tbody>
    </table>
  );
}

/** Companies side by side in several figures. The company stays in view when a narrow screen scrolls the rest. */
export function CompaniesTable({ rows, notes = [] }: { rows: Record<string, unknown>[]; notes?: string[] }) {
  const columns = Object.keys(rows[0]);
  const shown = (v: unknown) => (v === null || v === undefined ? "—" : typeof v === "number" ? figureNumber(v) : longDate(String(v)));
  return (
    <>
    <div className="ag-figures" tabIndex={0} role="group" aria-label="Companies compared">
      <table className="ag-table">
        <thead><tr>{columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{columns.map((c) => <td key={c} className={c === columns[0] ? undefined : "ag-num"}>{c === columns[0] ? String(r[c]) : shown(r[c])}</td>)}</tr>)}</tbody>
      </table>
    </div>
    {notes.map((n) => <p key={n} className="ag-fig-note">{n}</p>)}
    </>
  );
}

/** From this many rows on, a figure can be put in another order and rows can be left out. */
const CHANGEABLE = 3;

/** An answer's figure: bars by default, the same rows as a table one click away. Both have the same height, so switching moves nothing. */
export function AnswerFigure({ figure: f, actions }: { figure: Figure; actions?: ReactNode }) {
  const chartable = hasChart(f);
  const [asTable, setAsTable] = useState(!chartable);
  const title = useId();
  const missing = missingText(f.missing, f.only);
  const [order, setOrder] = useState<"given" | "down" | "up">("given");
  const [out, setOut] = useState<string[]>([]);
  const kept = f.rows.map((r, i) => ({ ...r, id: `${i} ${r.name}` })).filter((r) => !out.includes(r.id));
  const rows = order === "given" ? kept : [...kept].sort((a, b) => (order === "down" ? b.value - a.value : a.value - b.value));
  const max = Math.max(...rows.map((r) => r.value), 0);
  const list = useRef<HTMLUListElement>(null);
  useFlip(list, `${order} ${out.join()}`);
  const changes = f.rows.length >= CHANGEABLE;
  // The pressed button goes with its row: the focus goes to the row that took its place, else to what is left to press.
  const whole = useRef<HTMLElement>(null);
  const from = useRef<number | null>(null);
  useLayoutEffect(() => {
    if (from.current === null) return;
    const left = whole.current!.querySelectorAll<HTMLElement>(".ag-leave");
    (left[Math.min(from.current, left.length - 1)] ?? whole.current!.querySelector<HTMLElement>(".ag-chip[data-out]"))?.focus({ preventScroll: true });
    from.current = null;
  }, [out]);
  const leaveOut = (id: string, at: number) => { from.current = at; setOut([...out, id]); };
  const takeBack = (id: string) => { from.current = 0; setOut(out.filter((x) => x !== id)); };
  const orderButton = (to: "down" | "up", text: string) => <button type="button" className="ag-chip" aria-pressed={order === to} onClick={() => setOrder(order === to ? "given" : to)}>{text}</button>;
  return (
    <section ref={whole} className="ag-fig" aria-labelledby={title} style={{ "--ag-rows": Math.min(f.rows.length, 10) } as React.CSSProperties}>
      <div className="ag-fig-head">
        <h3 id={title}>{f.title}</h3>
        {chartable && (
          <span className="seg" role="group" aria-label="Show as">
            <button type="button" aria-pressed={!asTable} onClick={() => setAsTable(false)}>Chart</button>
            <button type="button" aria-pressed={asTable} onClick={() => setAsTable(true)}>Table</button>
          </span>
        )}
        {actions}
      </div>
      <div className="ag-fig-body" tabIndex={0} role="group" aria-labelledby={title}>
        {asTable ? (
          <FigureTable figure={{ ...f, rows }} />
        ) : (
          <ul className="ag-bars" ref={list}>
            {rows.map((r, i) => (
              <li key={r.id} data-flip={r.id}>
                <span title={r.name}>{r.name}</span>
                <i style={{ width: `${max ? (r.value / max) * 100 : 0}%` }} aria-hidden="true" />
                <span className="ag-num">{figureValue(r.value, f.unit)}</span>
                {changes && rows.length > 1 && <button type="button" className="ag-leave" aria-label={`Leave out ${r.name}`} title={`Leave out ${r.name}`} onClick={() => leaveOut(r.id, i)}><Icon name="Reject" /></button>}
              </li>
            ))}
          </ul>
        )}
      </div>
      {changes && (
        <div className="ag-chips" role="group" aria-label="Change the figure">
          {orderButton("down", "Largest first")}{orderButton("up", "Smallest first")}
          {f.rows.map((r, i) => ({ name: r.name, id: `${i} ${r.name}` })).filter((r) => out.includes(r.id)).map((r) => (
            <button key={r.id} type="button" className="ag-chip" data-out aria-label={`Take ${r.name} back in`} onClick={() => takeBack(r.id)}>{r.name}<Icon name="Undo" /></button>
          ))}
        </div>
      )}
      {out.length > 0 && <p className="ag-fig-note" role="status">{out.length === 1 ? "1 row" : `${out.length} rows`} left out here. The answer and the export keep {out.length === 1 ? "it" : "them"}.</p>}
      {missing && <p className="ag-fig-note">{missing}</p>}
    </section>
  );
}
