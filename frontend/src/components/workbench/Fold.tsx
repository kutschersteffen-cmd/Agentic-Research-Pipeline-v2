import type { ReactNode } from "react";

type Props = { id?: string; title: ReactNode; summary?: ReactNode; end?: ReactNode; open?: boolean; hidden?: boolean; onToggle?: (open: boolean) => void; children: ReactNode };

/** One topic as a line that opens and closes: its title, a short summary and, on the right, a count or a result.
 * Without `onToggle` it keeps its own state and `open` is only how it starts. */
export function Fold({ id, title, summary, end, open, hidden, onToggle, children }: Props) {
  return (
    <details id={id} className="wb-fold" open={open} hidden={hidden} onToggle={onToggle && ((e) => onToggle(e.currentTarget.open))}>
      <summary><b>{title}</b><span>{summary}</span><span>{end}</span></summary>
      <div className="wb-fold-body">{children}</div>
    </details>
  );
}
