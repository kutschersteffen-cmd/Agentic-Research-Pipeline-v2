import "./ui.css";

/** Grey rows at the height the real ones will have, so nothing jumps when they come. `what` is said to a screen reader. */
export const RowsLoading = ({ rows, what = "Loading", compact = false }: { rows: number; what?: string; compact?: boolean }) => (
  <div className="ui-rows" data-compact={compact || undefined} role="status"><span className="visually-hidden">{what}</span>{Array.from({ length: rows }, (_, i) => <i key={i} />)}</div>
);
