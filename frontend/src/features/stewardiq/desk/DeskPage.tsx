import "../../../styles/portfolios.css";
import "../../../styles/widgets.css";
import "../../data_hub/companies/companyPanel.css";
import "../../data_hub/companies/companyStewardship.css";
import "./desk.css";
import type { ReactNode } from "react";
import { detailOf } from "../../../lib/board";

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
export function Waiting({ query }: { query: { error: unknown; isPending: boolean; refetch: () => unknown } }) {
  if (query.error) return <p className="error-text" role="alert">{detailOf(query.error)} <button type="button" className="link-button" onClick={() => void query.refetch()}>Try again</button></p>;
  return query.isPending ? <p className="muted loading" role="status">Loading…</p> : null;
}
