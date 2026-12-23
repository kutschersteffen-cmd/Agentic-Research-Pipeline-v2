import type { ReactNode } from "react";

export type Column = { name: string; number?: boolean; /** Long text: cut in the cell, whole on hover. */ long?: boolean; /** Of the table's width, in percent; once given, every column needs one. */ width?: number };
export type Row = { key: string; cells: ReactNode[]; /** Makes the row clickable, and the text of its long cell (else its first one) a button. */ onOpen?: () => void };

/** Ten rows are visible, the rest scrolls inside. */
export function DataTable({ label, columns, rows }: { label: string; columns: Column[]; rows: Row[] }) {
  const main = Math.max(0, columns.findIndex((c) => c.long));
  return (
    <div className="va-table" tabIndex={0} role="region" aria-label={label} data-fixed={columns[0].width !== undefined || undefined}>
      <table>
        {columns[0].width && <colgroup>{columns.map((c) => <col key={c.name} style={{ width: `${c.width}%` }} />)}</colgroup>}
        <thead><tr>{columns.map((c) => <th key={c.name} scope="col" data-number={c.number || undefined}>{c.name}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} data-opens={r.onOpen ? true : undefined} onClick={r.onOpen}>
              {r.cells.map((cell, i) => (
                <td key={columns[i].name} data-number={columns[i].number || undefined} data-long={columns[i].long || undefined} title={columns[i].long && typeof cell === "string" ? cell : undefined}>
                  {r.onOpen && i === main ? <button type="button">{cell}</button> : cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A vote as a dot: filled when it was against management. */
export function VoteDot({ against, name }: { against: boolean; name?: string }) {
  return <i className="va-dot" data-against={against || undefined} role={name ? "img" : undefined} aria-label={name} aria-hidden={name ? undefined : true} />;
}
