import type { ReactNode } from "react";
import "../styles/screenLinear.css";

export type Crumb = [label: string, href?: string];

/** Head of the inner Transition Intel screens (spec transition-intel-linear): breadcrumb row, title, lead
 * and an optional control on the right. Crumbs after the workspace; the last one is the current page. */
export function ScreenHead({ crumbs, title, lead, id, aside }: { crumbs: Crumb[]; title: string; lead?: ReactNode; id?: ReactNode; aside?: ReactNode }) {
  const all: Crumb[] = [["Transition Intel", "#/transitionIntel"], ...crumbs];
  return (
    <header className="scr-head">
      <nav aria-label="Breadcrumb" className="scr-crumbs">
        <ol>
          {all.map(([label, href], i) => {
            const last = i === all.length - 1;
            return (
              <li key={`${i}-${label}`}>
                {last || !href ? <span aria-current={last ? "page" : undefined}>{label}</span> : <a href={href}>{label}</a>}
              </li>
            );
          })}
        </ol>
      </nav>
      <div className="scr-title">
        <div className="scr-title-text">
          <h1>{title}</h1>
          {id && <p className="scr-id">{id}</p>}
          {lead && <p className="scr-lead">{lead}</p>}
        </div>
        {aside && <div className="scr-aside">{aside}</div>}
      </div>
    </header>
  );
}
