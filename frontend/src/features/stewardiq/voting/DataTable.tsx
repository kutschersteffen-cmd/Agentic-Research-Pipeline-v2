import type { ReactNode } from "react";
import type { Line } from "./api";
import type { NameOf } from "./names";

export type Column = { name: string; number?: boolean; /** Long text: cut in the cell, whole on hover. */ long?: boolean; /** Of the table's width, in percent; once given, every column needs one. */ width?: number;
  /** Left out where the table is narrower than all its columns need. */ extra?: boolean;
  /** Makes the name a button that sorts the rows. */ sorted?: "ascending" | "descending" | "none"; onSort?: () => void };
export type Row = { key: string; cells: ReactNode[]; /** Makes the row clickable, and the text of its long cell (else its first one) a button. */ onOpen?: () => void };

/** Ten rows are visible, the rest scrolls inside. */
export function DataTable({ label, columns, rows, total }: { label: string; columns: Column[]; rows: Row[]; /** Of all rows, when `rows` are only the first ones; a file says so. */ total?: number }) {
  const main = Math.max(0, columns.findIndex((c) => c.long));
  return (
    <div className="va-table" tabIndex={0} role="region" aria-label={label} data-fixed={columns[0].width !== undefined || undefined}>
      <table data-total={total}>
        {columns[0].width && <colgroup>{columns.map((c) => <col key={c.name} data-extra={c.extra || undefined} style={{ width: `${c.width}%` }} />)}</colgroup>}
        <thead><tr>{columns.map((c) => (
          <th key={c.name} scope="col" data-extra={c.extra || undefined} data-number={c.number || undefined} aria-sort={c.sorted}>
            {c.onSort ? <button type="button" onClick={c.onSort}>{c.name}<span aria-hidden="true">{c.sorted === "ascending" ? "↑" : c.sorted === "descending" ? "↓" : ""}</span></button> : c.name}
          </th>
        ))}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} data-opens={r.onOpen ? true : undefined} onClick={r.onOpen}>
              {r.cells.map((cell, i) => (
                <td key={columns[i].name} data-extra={columns[i].extra || undefined} data-number={columns[i].number || undefined} data-long={columns[i].long || undefined} title={typeof cell === "string" && !columns[i].number ? cell : undefined}>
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

export function OurVote({ line, names }: { line: Line; names: NameOf }) {
  return <span><VoteDot against={line.against_management} name={line.against_management ? "Against management" : undefined} />{line.vote ? names("vote", line.vote) : "–"}</span>;
}
