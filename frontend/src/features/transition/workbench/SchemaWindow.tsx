import { useEffect, useRef, type CSSProperties, type ReactNode } from "react";
import { choosable, type WindowRow } from "./tables";

/** The list of schemas: always five rows high, more scroll inside, so nothing below it moves (Steffen 2026-12-22). */
export function SchemaWindow({ rows, chosen, empty, onChoose }: { rows: WindowRow[]; chosen: string | null; empty: ReactNode; onChoose: (row: WindowRow) => void }) {
  const chosenRow = useRef<HTMLTableRowElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const shown = rows.some((r) => r.key === chosen);
  useEffect(() => {
    // Not scrollIntoView: that would also move the page.
    const [box, row] = [scroller.current, chosenRow.current];
    if (!box || !row) return;
    const head = box.querySelector("thead")?.offsetHeight ?? 0;
    if (row.offsetTop - head < box.scrollTop) box.scrollTop = row.offsetTop - head;
    else if (row.offsetTop + row.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTop = row.offsetTop + row.offsetHeight - box.clientHeight;
  }, [chosen, shown]);
  return (
    <div className="wb-scroll wb-fixed swb-window" ref={scroller} role="region" aria-label="Schemas" style={{ "--rows": 5 } as CSSProperties}>
      <table className="plain-table">
        <thead><tr><th scope="col">Schema</th><th scope="col">Used in</th><th scope="col" className="r">Fields</th><th scope="col">State</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} ref={r.key === chosen ? chosenRow : undefined} {...choosable(r.key === chosen, () => onChoose(r))}>
              <td title={r.name}>{r.name}{r.technicalId && <span className="swb-id">Technical id <code>{r.technicalId}</code></span>}</td><td>{r.usedIn}</td><td className="r">{r.fields}</td><td data-tone={r.tone}>{r.state}</td>
            </tr>
          ))}
          {!rows.length && <tr><td colSpan={4} className="muted">{empty}</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
