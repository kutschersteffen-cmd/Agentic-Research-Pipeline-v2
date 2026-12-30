import { CompanyCell } from "../ui/CompanyLogo";
import { ROW_TEXT, sourceText } from "../../lib/deskRows";
import type { DeskRow, DeskSource } from "../../types";
import { ReportPicker } from "./AskBox";
import { Icon } from "../Icon";

const CAN_OPEN = new Set<DeskRow["status"]>(["answered", "not_found"]);

/** One row per company. A row with something to show opens it in the right panel; one that needs a person says what to do. */
export function AnswerTable({ rows, sources, picked, onPick, onRetry, onReport }: {
  rows: DeskRow[]; sources: DeskSource[]; picked: number | null; onPick: (i: number) => void; onRetry: () => void; onReport: (row: DeskRow, file: File) => void;
}) {
  return (
    <table className="desk-table" aria-label="Answers">
      <thead><tr><th>Company</th><th>Answer</th><th>Source</th></tr></thead>
      <tbody>
        {rows.map((r, i) => {
          const opens = CAN_OPEN.has(r.status) && r.sentences !== undefined;
          const name = opens
            ? <button type="button" className="desk-name" onClick={(e) => { e.stopPropagation(); onPick(i); }}>{r.company_name}</button>
            : <span className="desk-name">{r.company_name}</span>;
          return (
            <tr key={`${r.company_id}-${r.upload_id}`} aria-selected={i === picked} data-opens={opens || undefined} onClick={opens ? () => onPick(i) : undefined}>
              {/* An answer from before the Desk answered per company can stand for several: "3 companies" has no logo. */}
              <td>{r.company_id || r.upload_id ? <CompanyCell company={r.company_id} name={r.company_name}>{name}</CompanyCell> : name}</td>
              <td data-status={r.status}>
                {r.status === "answered" ? <span className="desk-two" title={r.answer ?? undefined}>{r.answer}</span> : <span>{ROW_TEXT[r.status]}</span>}
                {(r.status === "failed" || r.status === "unreadable") && <button type="button" className="secondary" onClick={onRetry}><Icon name="Refresh" />Try again</button>}
                {r.status === "no_report" && r.company_id && <ReportPicker label="Upload a report" onFile={(file) => onReport(r, file)} />}
              </td>
              <td>{r.status === "answered" && (r.to_check ? <span className="desk-check">Check</span> : sourceText(r, sources))}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
