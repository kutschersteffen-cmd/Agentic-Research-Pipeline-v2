export type KeyFigure = { label: string; value: string; title?: string; note?: string; onOpen?: (el: HTMLElement) => void};

/** The figures an object page opens with (spec research-workbench, slice 3). A figure with `onOpen` is the button to its source;
 * `note` is the line under the value (its year, a share). A figure with no value shows "—". */
export function KeyFigures({ figures }: { figures: KeyFigure[] }) {
  return (
    <dl className="key-figures">
      {figures.map(({ label, value, title, note, onOpen }) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd title={title}>{value && onOpen ? <button type="button" className="link-button" onClick={(e) => onOpen(e.currentTarget)}>{value}</button> : value || "—"}</dd>
          {note && <dd className="note">{note}</dd>}
        </div>
      ))}
    </dl>
  );
}
