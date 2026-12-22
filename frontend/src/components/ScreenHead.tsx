import type { ReactNode } from "react";
import { useReportScreenTitle } from "../lib/screenTitle";
import "../styles/screenLinear.css";

export type Crumb = [label: string, href?: string];

/** Head of the inner screens of a workspace (Design Studio by default, Theme Lab through `workspace`) (spec transition-intel-linear): the page bar with breadcrumbs, title
  * and an optional control on the right, then the lead. `reportTitle` is set by the Design Studio screens. Crumbs after the workspace; the last one is the current page. */
export function ScreenHead({ crumbs, title, lead, id, aside, icon, className, workspace = ["Design Studio", "#/transitionIntel"], reportTitle }: { crumbs: Crumb[]; title: string; lead?: ReactNode; id?: ReactNode; aside?: ReactNode; icon?: ReactNode; className?: string; workspace?: Crumb; reportTitle?: boolean }) {
  // `reportTitle`: a Design Studio screen (root class `ds-page`) names the browser tab and the panel head by its title.
  useReportScreenTitle(reportTitle ? title : null);
  const all: Crumb[] = [workspace, ...crumbs];
  return (
    <header className={className ? `scr-head ${className}` : "scr-head"}>
      <div className="page-bar">
        {icon && <span className="scr-icon">{icon}</span>}
        <nav aria-label="Breadcrumb" className="scr-crumbs">
          <ol>
            {all.map(([label, href], i) => {
              const last = i === all.length - 1;
              return (
                <li key={`${i}-${label}`} className={last && label === title ? "visually-hidden" : undefined}>
                  {last || !href ? <span aria-current={last ? "page" : undefined}>{label}</span> : <a href={href}>{label}</a>}
                </li>
              );
            })}
          </ol>
        </nav>
        <h1>{title}</h1>
        {aside && <div className="scr-aside">{aside}</div>}
      </div>
      {id && <p className="scr-id">{id}</p>}
      {lead && <p className="scr-lead">{lead}</p>}
    </header>
  );
}
