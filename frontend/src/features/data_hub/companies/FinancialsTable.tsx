import { Fragment, type CSSProperties } from "react";
import { Marks, type OpenFact } from "./Marks";
import { commonCurrency, financialLines, statementGroups, type Cell, type Financials, type Statements } from "./companyFinancials";
import "./companyOverview.css";

function FinancialCell({ cell, onFact }: { cell: Cell; onFact: OpenFact }) {
  if (cell.factId == null) return <>{cell.text}</>;
  return <><button type="button" className="link-button" title={cell.title} onClick={(e) => onFact(cell.factId!, e.currentTarget)}>{cell.text}</button><Marks marks={cell.marks ?? []} /></>;
}

/** Every stored year as a column, every figure as a row; a stored figure opens its source. With `all`, every figure of the statements by group. */
export function FinancialsTable({ financials, all, onFact }: { financials: Financials; all?: Statements; onFact: OpenFact }) {
  const { years } = all ?? financials;
  const groups = all ? statementGroups(all) : [{ title: "", lines: financialLines(financials) }];
  const lines = groups.flatMap((g) => g.lines);
  const currency = commonCurrency(financials);
  if (!lines.length) return <p className="muted">No financials stored yet.</p>;
  return (
    <div className="scroll-box">
      <table className="co-table ov-financials" style={{ "--years": years.length } as CSSProperties}>
        <caption className="visually-hidden">Financials</caption>
        <thead><tr><th scope="col">{currency || <span className="visually-hidden">Figure</span>}</th>{years.map((y) => <th key={y} scope="col">FY{y}</th>)}</tr></thead>
        <tbody>
          {groups.map(({ title, lines }) => (
            <Fragment key={title}>
              {title && <tr className="ov-group"><th scope="rowgroup" colSpan={years.length + 1}>{title}</th></tr>}
              {lines.map(({ label, cells }) => (
                <tr key={label}><th scope="row">{label}</th>{cells.map((c, i) => <td key={years[i]} className="mono"><FinancialCell cell={c} onFact={onFact} /></td>)}</tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}
