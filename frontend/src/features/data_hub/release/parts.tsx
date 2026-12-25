import type { ReactNode } from "react";
import { PageBar, type Crumb } from "../../../components/PageBar";
import { NO_HOLDINGS_ACCESS, lacksHoldingsAccess } from "../portfolios/queries";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { WorkButton } from "../../../components/WorkButton";
import { Icon } from "../../../components/Icon";

/** The frame of every Release page: the fixed bar with the title and the pages `above` it, then the page. */
export function HubPage({ title, above, children }: { title: string; above?: Crumb[]; children: ReactNode }) {
  return (
    <div className="page wb-page pf-page dr-page">
      <header><PageBar title={title} above={above} /></header>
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

/** Points as a list in a scroll window, a long one with a search; `actions` stand at the end of a row. */
export function PointList({ points, actions }: { points: S["HubPoint"][]; actions?: (point: S["HubPoint"]) => ReactNode }) {
  const { shown, search } = useListSearch(points, (point) => `${point.title} ${point.detail}`, "Search points");
  return (
    <>
      {search}
      <ul className="dr-list scroll-box">
        {shown.map((point) => (
          <li key={point.point_id} data-needs-you={!!actions || undefined}>
            <span>{point.title}{point.detail && <small>{point.detail}</small>}</span>
            {actions?.(point)}
          </li>
        ))}
      </ul>
    </>
  );
}

type Read = { isPending: boolean; error: Error | null; refetch: () => Promise<unknown> };

/** Stands in for what is not there yet: loading, no holdings access, or what failed and what still holds. */
export function NotRead({ read, failed }: { read: Read; failed: string }) {
  if (lacksHoldingsAccess(read.error)) return <p role="alert">Needs holdings access. <span className="muted">{NO_HOLDINGS_ACCESS.split(". ")[1]}</span></p>;
  if (read.error) return <div className="dr-failed"><p className="error-text" role="alert">{failed}</p><WorkButton onClick={read.refetch}><Icon name="Refresh" />Try again</WorkButton></div>;
  return <p className="muted loading" role="status">Loading…</p>;
}
