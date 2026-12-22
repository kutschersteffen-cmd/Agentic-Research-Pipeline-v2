import type { ReactNode } from "react";

/** The head of an Argus screen: the page bar with the screen's title and its buttons on the right; `what` it shows is the first line under the bar. */
export function ScreenHead({ title, what, children }: { title: string; what?: ReactNode; children?: ReactNode }) {
  return (
    <>
      <header className="scr-head page-bar">
        <h1>{title}</h1>
        {children && <div className="scr-actions">{children}</div>}
      </header>
      {what && <p className="page-what">{what}</p>}
    </>
  );
}
