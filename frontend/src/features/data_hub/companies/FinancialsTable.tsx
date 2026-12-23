import type { CSSProperties } from "react";
import { Marks, type OpenFact } from "./Marks";
import { commonCurrency, financialLines, type Cell, type Financials } from "./companyFinancials";
import "./companyOverview.css";

function FinancialCell({ cell, onFact }: { cell: Cell; onFact: OpenFact }) {
  if (cell.factId == null) return <>{cell.text}</>;
  return <><button type="button" className="link-button" title={cell.title} onClick={(e) => onFact(cell.factId!, e.currentTarget)}>{cell.text}</button><Marks marks={cell.marks ?? []} /></>;
}

/** Every stored year as a column, every figure as a row; a stored figure opens its source. */
export function FinancialsTable({ financials, onFact }: { financials: Financials; onFact: OpenFact }) {
  const { years } = financials;
  const lines = financialLines(financials);
  const currency = commonCurrency(financials);
  if (!lines.length) return <p className="muted">No financials stored yet.</p>;
  return (
    <div className="scroll-box">
      <table className="co-table ov-financials" style={{ "--years": years.length } as CSSProperties}>
        <caption className="visually-hidden">Financials</caption>
        <thead><tr><th scope="col">{currency || <span className="visually-hidden">Figure</span>}</th>{years.map((y) => <th key={y} scope="col">FY{y}</th>)}</tr></thead>
        <tbody>
          {lines.map(({ label, cells }) => (
            <tr key={label}><th scope="row">{label}</th>{cells.map((c, i) => <td key={years[i]} className="mono"><FinancialCell cell={c} onFact={onFact} /></td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
