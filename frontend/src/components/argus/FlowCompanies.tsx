import { useRef, useState } from "react";
import { useListSearch } from "../../lib/useListSearch";
import type { FlowRow } from "../../types";
import { Icon } from "../Icon";

/** Companies in the page at first; more load when the list is scrolled to its end (spec new-screens, Many companies). */
const PAGE = 200;

/** "In this extraction" on Companies: what the study holds, with a remove button on each while the list may still change. The search
 * covers all of them; the window holds the first 200 and loads more when it is scrolled to its end. */
export function FlowCompanies({ rows, confirmed, busy, onRemove }: {
  rows: FlowRow[];
  /** The companies are settled: the table below says the rest, so only the count stays. */
  confirmed: boolean;
  busy: boolean;
  /** The company leaves the study; true when it did. */
  onRemove: (companyId: string) => Promise<boolean>;
}) {
  const [limit, setLimit] = useState(PAGE);
  const { shown, search } = useListSearch(rows, (r) => `${r.name} ${r.sector ?? ""} ${r.country ?? ""}`, "Search the companies", false, "No company matches.");
  const box = useRef<HTMLElement>(null);
  const remove = async (id: string, next: string | undefined) => {
    if (!(await onRemove(id))) return;
    // the next row's button, not the page; with no row left, the list itself
    requestAnimationFrame(() => (next ? document.querySelector<HTMLElement>(`[data-in-extraction="${CSS.escape(next)}"] [data-remove]`) : box.current)?.focus());
  };
  return (
    <section ref={box} tabIndex={-1} className="stp-in" aria-label="In this extraction">
      <div className="stp-in-head">
        <h2>In this extraction</h2>
        <span className="muted" role="status">{rows.length.toLocaleString("en-US")} {rows.length === 1 ? "company" : "companies"}</span>
      </div>
      {!confirmed && search}
      {confirmed ? null : rows.length === 0 ? (
        <p className="muted">No company yet. Choose them on the left.</p>
      ) : (
        <ul
          className="scroll-box stp-in-list" aria-label="Companies in this extraction" tabIndex={0}
          onScroll={(e) => { const b = e.currentTarget; if (b.scrollTop + b.clientHeight >= b.scrollHeight - 80) setLimit((n) => (n < shown.length ? n + PAGE : n)); }}
        >
          {shown.slice(0, limit).map((r, i) => (
            <li key={r.company_id} data-in-extraction={r.company_id}>
              <Icon name="Company" />
              <span className="stp-in-name">
                <span>{r.name}</span>
                <span className="muted">{r.documents > 0 ? "Report on file" : "No report yet"}</span>
              </span>
              <button type="button" className="link-button" data-remove disabled={busy} aria-label={`Remove ${r.name}`} title={`Remove ${r.name}`} onClick={() => void remove(r.company_id, (shown[i + 1] ?? shown[i - 1])?.company_id)}>
                <Icon name="Reject" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
