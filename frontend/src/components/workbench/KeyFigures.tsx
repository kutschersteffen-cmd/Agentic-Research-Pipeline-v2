export type KeyFigure = { label: string; value: string; title?: string; note?: string; onOpen?: (el: HTMLElement) => void; onSource?: () => void };

/** The figures an object page opens with (spec research-workbench, slice 3). A figure with a `onSource` carries a link `Source`;
 * one with `onOpen` is itself the button to its source; `note` is the line under the value (its year, a share). A figure with no value shows "—" and no link. */
export function KeyFigures({ figures }: { figures: KeyFigure[] }) {
  return (
    <dl className="key-figures">
      {figures.map(({ label, value, title, note, onOpen, onSource }) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd title={title}>{value && onOpen ? <button type="button" className="link-button" onClick={(e) => onOpen(e.currentTarget)}>{value}</button> : value || "—"}</dd>
          {note && <dd className="note">{note}</dd>}
          {onSource && value && (
            <a href="#/" onClick={(e) => { e.preventDefault(); onSource(); }}>Source</a>
          )}
        </div>
      ))}
    </dl>
  );
}
