import type { ReactNode } from "react";

/** One topic as a line that opens and closes: its title, a short summary and, on the right, a count or a result. */
export function Fold({ title, summary, end, open, children }: { title: ReactNode; summary?: ReactNode; end?: ReactNode; open?: boolean; children: ReactNode }) {
  return (
    <details className="wb-fold" open={open}>
      <summary><b>{title}</b><span>{summary}</span><span>{end}</span></summary>
      <div className="wb-fold-body">{children}</div>
    </details>
  );
}
