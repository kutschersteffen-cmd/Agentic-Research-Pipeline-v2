export type KeyFigure = { label: string; value: string; unit?: string; title?: string; note?: string; onOpen?: (el: HTMLElement) => void};

/** The figures an object page opens with (spec research-workbench, slice 3). A figure with `onOpen` is the button to its source;
 * `unit` stands small beside the value, `note` is the line under it (its year, a share). A figure with no value shows "—". */
export function KeyFigures({ figures }: { figures: KeyFigure[] }) {
  return (
    <dl className="key-figures">
      {figures.map(({ label, value, unit, title, note, onOpen }) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd title={title}>{value && onOpen ? <button type="button" className="link-button" onClick={(e) => onOpen(e.currentTarget)}>{value}</button> : value && unit ? <><span>{value}</span> <small>{unit}</small></> : value || "—"}</dd>
          {note && <dd className="note">{note}</dd>}
        </div>
      ))}
    </dl>
  );
}
