import type { ReactNode } from "react";
import { useKeepFocus } from "./useKeepFocus";

/** A wide left side for one task, and what happens after it on the right. The left side takes the focus from a button that is gone, on opening
 * and whenever `step` changes. */
export function WideSplit({ label, next, step = next, children }: { label?: string; next: string; step?: unknown; children: ReactNode }) {
  const pane = useKeepFocus(step);
  return (
    <div className="swb-split swb-split-wide">
      <section className="swb-left" aria-label={label} ref={pane} tabIndex={-1}>{children}</section>
      <section className="swb-right"><h2>What happens next</h2><p className="muted">{next}</p></section>
    </div>
  );
}
