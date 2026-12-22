import type { ReactNode } from "react";
import { useReportScreenTitle } from "../lib/screenTitle";
import "../styles/screenLinear.css";

/** Head of the inner screens of a workspace: the page bar with the screen's title, then the lead with an optional control on its right.
  * The bar holds nothing else (Steffen 2026-12-22), so it looks the same on every page: the workspace and the way back are in the left pane. `reportTitle` is set by the Design Studio screens. */
export function ScreenHead({ title, lead, id, aside, className, reportTitle }: { title: string; lead?: ReactNode; id?: ReactNode; aside?: ReactNode; className?: string; reportTitle?: boolean }) {
  // `reportTitle`: a Design Studio screen (root class `ds-page`) names the browser tab and the panel head by its title.
  useReportScreenTitle(reportTitle ? title : null);
  return (
    <header className={className ? `scr-head ${className}` : "scr-head"}>
      <div className="page-bar">
        <h1>{title}</h1>
      </div>
      {id && <p className="scr-id">{id}</p>}
      {aside ? <div className="page-sub">{lead && <p className="scr-lead">{lead}</p>}<div className="scr-aside">{aside}</div></div> : lead && <p className="scr-lead">{lead}</p>}
    </header>
  );
}
