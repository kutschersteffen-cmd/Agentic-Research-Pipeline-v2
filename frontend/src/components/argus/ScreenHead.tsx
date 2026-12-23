import type { ReactNode } from "react";

/** The head of an Argus screen: the page bar with the screen's title only; the row under it says `what` the screen shows and holds its buttons. */
export function ScreenHead({ title, what, children }: { title: string; what?: ReactNode; children?: ReactNode }) {
  return (
    <>
      <header className="scr-head page-bar"><h1>{title}</h1></header>
      {children
        ? <div className="page-sub">{what && <p className="page-what">{what}</p>}<div className="scr-actions">{children}</div></div>
        : what && <p className="page-what">{what}</p>}
    </>
  );
}
