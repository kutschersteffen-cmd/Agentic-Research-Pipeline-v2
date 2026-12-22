export type KeyFigure = { label: string; value: string; title?: string; onSource?: () => void };

/** The figures an object page opens with (spec research-workbench, slice 3). A figure with a `onSource` carries a link `Source`;
 * a figure with no value shows "—" and no link. */
export function KeyFigures({ figures }: { figures: KeyFigure[] }) {
  return (
    <dl className="key-figures">
      {figures.map(({ label, value, title, onSource }) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd title={title}>{value || "—"}</dd>
          {onSource && value && (
            <a href="#/" onClick={(e) => { e.preventDefault(); onSource(); }}>Source</a>
          )}
        </div>
      ))}
    </dl>
  );
}
