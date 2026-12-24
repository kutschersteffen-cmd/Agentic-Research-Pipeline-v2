import { Icon } from "../Icon";
/** Grey rows at the height the real ones will have, so nothing jumps when they come. */
export const RowsLoading = ({ rows }: { rows: number }) => <div className="inbox-skeleton" role="status" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <i key={i} />)}</div>;

export function LoadFailed({ title, text, onRetry }: { title: string; text: string; onRetry: () => void }) {
  return (
    <div className="inbox-failed" role="alert">
      <div><b>{title}</b><p>{text}</p></div>
      <button type="button" className="ibx-ghost" onClick={onRetry}><Icon name="Refresh" />Try again</button>
    </div>
  );
}
