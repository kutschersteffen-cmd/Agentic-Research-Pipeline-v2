import { useId, useState, type ReactNode } from "react";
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

/** An answer's figure: bars by default, the same rows as a table one click away. Both have the same height, so switching moves nothing. */
export function AnswerFigure({ figure: f, actions }: { figure: Figure; actions?: ReactNode }) {
  const chartable = hasChart(f);
  const [asTable, setAsTable] = useState(!chartable);
  const title = useId();
  const missing = missingText(f.missing, f.only);
  const max = Math.max(...f.rows.map((r) => r.value));
  return (
    <section className="ag-fig" aria-labelledby={title} style={{ "--ag-rows": Math.min(f.rows.length, 10) } as React.CSSProperties}>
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
          <FigureTable figure={f} />
        ) : (
          <ul className="ag-bars">
            {f.rows.map((r, i) => (
              <li key={i}>
                <span title={r.name}>{r.name}</span>
                <i style={{ width: `${(r.value / max) * 100}%` }} aria-hidden="true" />
                <span className="ag-num">{figureValue(r.value, f.unit)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {missing && <p className="ag-fig-note">{missing}</p>}
    </section>
  );
}
