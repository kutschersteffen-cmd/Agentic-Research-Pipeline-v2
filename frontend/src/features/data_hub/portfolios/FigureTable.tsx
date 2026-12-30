import type { ReactNode } from "react";
import { CompanyLogo } from "../../../components/ui/CompanyLogo";

/** The table side of a widget: one row per thing, its name first, figures right-aligned. A row with an `href` or `onOpen` opens. */
export type Column<Row> = { label: string; text: (row: Row) => string; figure?: boolean; /** Long text is cut with "…" and stands in full in the tooltip. */ clip?: boolean; /** The palette colour that marks the head. */ mark?: number; /** Draws the cell, where it is more than its text. */ cell?: (row: Row) => ReactNode };
/** A column that also goes into a file, where a number stands alone and the head names its unit. */
export type FileColumn<Row> = Column<Row> & { fileLabel: string; value: (row: Row) => string | number | null };
type Named = { key: string; label: string };

/** The same table for a file. */
export const inFile = <Row extends Named>(name: string, rows: Row[], columns: FileColumn<Row>[]) => ({
  columns: [name, ...columns.map((c) => c.fileLabel)],
  rows: rows.map((row) => [row.label, ...columns.map((c) => c.value(row))]),
});

export function FigureTable<Row extends Named>({ name, rows, columns, hrefOf, onOpen, logoOf }: {
  /** What a row is; the head of the first column. */
  name: string;
  rows: Row[];
  columns: Column<Row>[];
  hrefOf?: (row: Row) => string;
  onOpen?: (row: Row) => void;
  /** The company whose logo stands before the name. A row without one keeps the space, so that all names start at one edge. */
  logoOf?: (row: Row) => string | undefined;
}) {
  const open = onOpen ?? (hrefOf && ((row: Row) => { window.location.hash = hrefOf(row); }));
  // A click on the name reaches the row.
  const label = (row: Row) => (hrefOf ? <a href={hrefOf(row)}>{row.label}</a> : onOpen ? <button type="button" className="link-button">{row.label}</button> : row.label);
  const named = (row: Row) => {
    if (!logoOf) return label(row);
    const company = logoOf(row);
    return <span className="ui-company">{company ? <CompanyLogo company={company} name={row.label} /> : <i className="ui-no-logo" />}<span>{label(row)}</span></span>;
  };
  return (
    <div className="table-wrap pf-scroll">
      <table className="data-table pf-table pf-figures">
        <thead><tr><th>{name}</th>{columns.map((c) => <th key={c.label} className={c.figure ? "r" : undefined}>{c.mark === undefined ? c.label : <span className="pf-name" title={c.label}><SideMark color={c.mark} />{c.label}</span>}</th>)}</tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} onClick={open && (() => open(row))}>
              <td title={row.label}>{named(row)}</td>
              {columns.map((c) => <td key={c.label} className={c.figure ? "r" : c.clip ? "pf-clip" : undefined} title={c.clip ? c.text(row) : undefined}>{(c.cell ?? c.text)(row)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The square in the colour a portfolio has in the charts. */
export const SideMark = ({ color }: { color: number }) => <i className="pf-mark" aria-hidden="true" style={{ background: `var(--c${color})` }} />;
