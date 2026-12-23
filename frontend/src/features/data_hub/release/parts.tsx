import type { ReactNode } from "react";
import { NO_HOLDINGS_ACCESS, lacksHoldingsAccess } from "../portfolios/queries";
import { WorkButton } from "../../../components/WorkButton";

/** The frame of every Release page: the fixed bar with only the title, then the page. */
export function HubPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="page wb-page pf-page dr-page">
      <header><div className="page-bar"><h1>{title}</h1></div></header>
      {children}
    </div>
  );
}

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="wb-section" aria-label={title}>
      <div className="dr-head"><h2>{title}</h2>{aside}</div>
      {children}
    </section>
  );
}

type Read = { isPending: boolean; error: Error | null; refetch: () => Promise<unknown> };

/** Stands in for what is not there yet: loading, no holdings access, or what failed and what still holds. */
export function NotRead({ read, failed }: { read: Read; failed: string }) {
  if (lacksHoldingsAccess(read.error)) return <p role="alert">Needs holdings access. <span className="muted">{NO_HOLDINGS_ACCESS.split(". ")[1]}</span></p>;
  if (read.error) return <div className="dr-failed"><p className="error-text" role="alert">{failed}</p><WorkButton onClick={read.refetch}>Try again</WorkButton></div>;
  return <p className="muted loading" role="status">Loading…</p>;
}
