import "../../../styles/portfolios.css";
import "../../../styles/widgets.css";
import "../../data_hub/companies/companyPanel.css";
import "../../data_hub/companies/companyStewardship.css";
import "./desk.css";
import type { ReactNode } from "react";
import { LoadError } from "../../../components/LoadError";

/** The frame of every page of the desk: the fixed headline and what stands under it. */
export function Frame({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="page wb-page pf-page dk-page">
      <header><div className="page-bar"><h1>{title}</h1></div></header>
      {children}
    </div>
  );
}

/** The line instead of the content while it loads or when it could not. */
export function Waiting({ query, what = "This page" }: { query: { error: unknown; isPending: boolean; refetch: () => unknown }; what?: string }) {
  if (query.error) return <LoadError what={what} error={query.error} onRetry={query.refetch} />;
  return query.isPending ? <p className="muted loading" role="status">Loading…</p> : null;
}
