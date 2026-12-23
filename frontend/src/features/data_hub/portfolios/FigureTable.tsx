/** The table side of a widget: one row per thing, its name first, figures right-aligned. A row with an `href` opens it. */
export type Column<Row> = { label: string; text: (row: Row) => string; figure?: boolean };
type Named = { key: string; label: string };

export function FigureTable<Row extends Named>({ name, rows, columns, hrefOf }: {
  /** What a row is; the head of the first column. */
  name: string;
  rows: Row[];
  columns: Column<Row>[];
  hrefOf?: (row: Row) => string;
}) {
  return (
    <div className="table-wrap pf-scroll">
      <table className="data-table pf-table pf-figures">
        <thead><tr><th>{name}</th>{columns.map((c) => <th key={c.label} className={c.figure ? "r" : undefined}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} onClick={hrefOf && (() => { window.location.hash = hrefOf(row); })}>
              <td>{hrefOf ? <a href={hrefOf(row)}>{row.label}</a> : row.label}</td>
              {columns.map((c) => <td key={c.label} className={c.figure ? "r" : undefined}>{c.text(row)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
