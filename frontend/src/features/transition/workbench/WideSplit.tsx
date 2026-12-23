import type { ReactNode } from "react";

/** A wide left side for one task, and what happens after it on the right. */
export function WideSplit({ label, next, children }: { label?: string; next: string; children: ReactNode }) {
  return (
    <div className="swb-split swb-split-wide">
      <section className="swb-left" aria-label={label}>{children}</section>
      <section className="swb-right"><h2>What happens next</h2><p className="muted">{next}</p></section>
    </div>
  );
}
