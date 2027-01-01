import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { Modal } from "../../../components/ui/Modal";
import { cellsOf, isEmptyRow, pasted, withRow, type Column, type Form, type TypedRow } from "./tables";

/** Up to so many rows are read at a glance. */
const NO_SEARCH_UP_TO = 10;
const KEYED: Column[] = ["key", "value", "source"];
const SINGLE: Column[] = ["value", "source"];
type Change = (next: (rows: TypedRow[]) => TypedRow[]) => void;

/** Only the row that changed is drawn again: a table has up to 2,000. */
const Row = memo(function Row({ row, index, columns, labels, readOnly, change, paste, remove }: {
  row: TypedRow; index: number; columns: Column[]; labels: Record<Column, string>; readOnly: boolean; change: Change; paste: (cells: string[][], row: number, column: number) => void; remove: ((index: number) => void) | null;
}) {
  return (
    <tr>
      {columns.map((column, at) => (
        <td key={column} className={column === "value" ? "rt-value" : undefined}>
          {readOnly ? row[column] : (
            <input aria-label={`${labels[column]}, row ${index + 1}`} value={row[column]} placeholder={column === "source" ? "Document and page" : undefined}
              onChange={(e) => { const text = e.target.value; change((rows) => rows.map((r, i) => (i === index ? { ...r, [column]: text } : r))); }}
              onPaste={(e) => {
                const cells = cellsOf(e.clipboardData.getData("text/plain"));
                if (!cells) return;
                e.preventDefault();
                paste(cells, index, at);
              }} />
          )}
        </td>
      ))}
      {remove && <td className="rt-x"><button type="button" className="secondary" aria-label={`Remove row ${index + 1}`} title="Remove row" onClick={() => remove(index)}><Icon name="Reject" /></button></td>}
    </tr>
  );
});

/** `Paste from a spreadsheet`: the copied columns, added below the rows that are filled. */
function PasteWindow({ heads, onAdd, onClose }: { heads: string[]; onAdd: (cells: string[][]) => void; onClose: () => void }) {
  const [text, setText] = useState("");
  return (
    <Modal title="Paste from a spreadsheet" compact onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="button" disabled={!text.trim()} onClick={() => onAdd(cellsOf(text) ?? [[text.trim()]])}>Add rows</button>
      </>
    )}>
      <label className="field-label">Copy three columns without their heads: {heads.join(", ")}
        <textarea rows={8} autoFocus value={text} onChange={(e) => setText(e.target.value)} />
      </label>
    </Modal>
  );
}

/** The rows of a table in a scroll window, to type or to paste. A table without a key name is one row. */
export function Rows({ form, readOnly, change }: { form: Form; readOnly: boolean; change: Change }) {
  const keyed = !!form.keyName.trim();
  const columns = keyed ? KEYED : SINGLE;
  const labels = useMemo(() => ({ key: form.keyName, value: "Value", source: "Source" }), [form.keyName]);
  const [find, setFind] = useState("");
  const [hits, setHits] = useState<Set<number> | null>(null); // the rows found when the search was typed: a row does not vanish while it is edited
  const [pasting, setPasting] = useState(false);
  const showAll = () => { setFind(""); setHits(null); };
  const [refused, setRefused] = useState(false);
  const paste = useCallback((cells: string[][], row: number, column: number) => {
    const hidden = hits !== null && cells.length > 1; // the rows below are not the ones on screen
    setRefused(hidden);
    if (!hidden) change((rows) => pasted(rows, keyed ? cells : cells.slice(0, 1), row, column, columns));
  }, [hits, change, keyed, columns]);
  const search = (text: string) => {
    setRefused(false);
    const wanted = text.trim().toLowerCase();
    setFind(text);
    setHits(wanted ? new Set(form.rows.flatMap((r, i) => (`${r.key}\n${r.value}\n${r.source}`.toLowerCase().includes(wanted) ? [i] : []))) : null);
  };
  const body = useRef<HTMLTableSectionElement>(null);
  const added = useRef(false);
  useEffect(() => {
    if (!added.current) return;
    added.current = false;
    body.current?.querySelector<HTMLInputElement>("tr:last-child input")?.focus();
  }, [form.rows.length]);
  const remove = useCallback((index: number) => {
    setFind("");
    setHits(null);
    change((rows) => (rows.length > 1 ? rows.filter((_, i) => i !== index) : withRow([])));
  }, [change]);

  return (
    <>
      {form.rows.length > NO_SEARCH_UP_TO && (
        <div className="list-search">
          <input type="search" aria-label="Search rows" placeholder="Search rows" value={find} onChange={(e) => search(e.target.value)} />
          <span className={refused ? "error-text" : "muted"} role="status">{refused ? "Clear the search to paste more than one row." : hits ? (hits.size ? `${hits.size} of ${form.rows.length}` : "Nothing matches.") : `${form.rows.length.toLocaleString("en-US")} rows`}</span>
        </div>
      )}
      <div className="scroll-box rt-window">
        <table className="rt-rows" aria-label="Rows">
          <thead><tr>{columns.map((c) => <th key={c} scope="col" className={c === "value" ? "rt-value" : undefined}>{labels[c]}</th>)}{keyed && !readOnly && <th className="rt-x"><span className="visually-hidden">Remove</span></th>}</tr></thead>
          <tbody ref={body}>
            {form.rows.map((row, i) => (!hits || hits.has(i)) && (
              <Row key={i} row={row} index={i} columns={columns} labels={labels} readOnly={readOnly} change={change} paste={paste} remove={keyed && !readOnly ? remove : null} />
            ))}
          </tbody>
        </table>
      </div>
      {keyed && !readOnly && (
        <div className="rt-line">
          <button type="button" className="secondary" onClick={() => { showAll(); added.current = true; change(withRow); }}><Icon name="Add" />Add row</button>
          <button type="button" className="secondary" onClick={() => setPasting(true)}>Paste from a spreadsheet</button>
        </div>
      )}
      {pasting && (
        <PasteWindow heads={columns.map((c) => labels[c])} onClose={() => setPasting(false)}
          onAdd={(cells) => { setPasting(false); showAll(); change((rows) => { const filled = rows.filter((r) => !isEmptyRow(r)); return pasted(filled, cells, filled.length, 0, columns); }); }} />
      )}
    </>
  );
}
