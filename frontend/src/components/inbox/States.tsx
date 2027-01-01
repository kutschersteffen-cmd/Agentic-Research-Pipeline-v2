import { Icon } from "../Icon";
export { RowsLoading } from "../ui/RowsLoading";

export function LoadFailed({ title, text, onRetry }: { title: string; text: string; onRetry: () => void }) {
  return (
    <div className="inbox-failed" role="alert">
      <div><b>{title}</b><p>{text}</p></div>
      <button type="button" className="ibx-ghost" onClick={onRetry}><Icon name="Refresh" />Try again</button>
    </div>
  );
}
