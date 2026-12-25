import "./ui.css";
import type { ReactNode } from "react";

/** How far a run is: a thin bar in front of its count. */
export function Progress({ percent, children }: { percent: number; children: ReactNode }) {
  return (
    <span className="ui-progress">
      <span role="progressbar" aria-label={`${percent}% done`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}><i style={{ width: `${percent}%` }} /></span>
      {children}
    </span>
  );
}
