import type { CSSProperties } from "react";

/** One line of a test's results: what it is about, and one cell per company. */
export interface ResultRow { key: string; name: string; applies?: string; cells: [text: string, tone: string | undefined][] }
export interface Cell { row: number; column: number }

/** Fields or rules × companies. A cell is chosen by its button; more companies than fit scroll sideways beside the fixed first column. */
export function ResultTable({ label, first, companies, rows, chosen, onChoose }: {
  label: string; first: string; companies: { company_id: string; name: string }[]; rows: ResultRow[]; chosen: Cell; onChoose: (cell: Cell) => void;
}) {
  const withApplies = rows.some((r) => r.applies);
  return (
    <div className="wb-scroll swb-fields swb-results" style={{ "--companies": companies.length } as CSSProperties}>
      <table className="plain-table" aria-label={label}>
        <thead>
          <tr><th scope="col">{first}</th>{withApplies && <th scope="col" className="swb-when">Applies</th>}{companies.map((c) => <th key={c.company_id} scope="col" title={c.name}>{c.name}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, row) => (
            <tr key={r.key} aria-selected={row === chosen.row}>
              <th scope="row">{r.name}</th>
              {withApplies && <td className="swb-when">{r.applies}</td>}
              {r.cells.map(([text, tone], column) => (
                <td key={companies[column].company_id}>
                  <button type="button" className="swb-cell" data-tone={tone} aria-pressed={row === chosen.row && column === chosen.column} onClick={() => onChoose({ row, column })}>{text}</button>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
