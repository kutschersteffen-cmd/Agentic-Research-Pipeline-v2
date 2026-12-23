import { Fragment, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { errorDetail } from "../lib/themeLayers";
import type { S } from "../types";
import { sharePercent } from "../lib/themeTracking";
import { TrackedThemeDetail } from "./TrackedThemeDetail";

type CatalogStatus = S["CatalogStatus"];
const STATUSES: CatalogStatus[] = ["candidate", "drafted", "failed", "merged"];

/** The theme catalog (spec theme-catalog, slice 6): the candidates with a status filter, the trend of the tracked ones (spec theme-tracking, slice 4), and the EXIOBASE sectors no taxonomy covers yet. */
export function ThemeCatalogView() {
  const [status, setStatus] = useState<CatalogStatus | "">("");
  const [open, setOpen] = useState<string | null>(null); // candidate_id of the row whose details show
  const candidates = useQuery({
    queryKey: ["theme-catalog", status],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-catalog", { params: { query: { status: status || undefined } } })).candidates,
    placeholderData: keepPreviousData, // the table stays while a new filter loads
  });
  const tracking = useQuery({
    queryKey: ["theme-tracking"],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-tracking")).themes,
  });
  const trends = new Map((tracking.data ?? []).map((t) => [t.candidate_id, t]));
  const gaps = useQuery({
    queryKey: ["theme-catalog", "gaps"],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-catalog/gaps")),
  });

  return (
    <>
      <section className="card">
        <h2>Theme candidates</h2>
        <label className="field-label">
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value as CatalogStatus | "")}>
            <option value="">All</option>
            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        {candidates.isError && <p className="error-text" role="alert">The catalog could not be loaded: {errorDetail(candidates.error)}</p>}
        {candidates.isPending && <p className="muted loading" role="status">Loading the catalog…</p>}
        {tracking.isPending && <p className="muted loading" role="status">Loading the theme tracking…</p>}
        {tracking.isError && <p className="error-text" role="alert">The theme tracking could not be loaded: {errorDetail(tracking.error)}</p>}
        {candidates.data?.length === 0 && <p className="help-text">No candidates yet. Import some with <code>arp theme-catalog import --seed</code>.</p>}
        {candidates.data && candidates.data.length > 0 && (
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Theme catalog, scrolls sideways">
            <table className="data-table stack-on-phone">
              <thead>
                <tr><th>Name</th><th>Status</th><th>Tracked</th><th>Trend</th><th>Share</th><th>Companies</th><th>Sources</th><th></th></tr>
              </thead>
              <tbody>
                {candidates.data.map((c) => {
                  const t = trends.get(c.candidate_id);
                  return (
                    <Fragment key={c.candidate_id}>
                      <tr>
                        <td data-label="Name">{c.name}</td>
                        <td data-label="Status"><span className="status-dot" data-state={c.status}>{c.status}</span></td>
                        <td data-label="Tracked">{c.tracked ? "yes" : ""}</td>
                        <td data-label="Trend">{t ? t.flag : "—"}</td>
                        <td data-label="Share">{t ? sharePercent(t.share) : "—"}</td>
                        <td data-label="Companies">{t ? t.company_count : "—"}</td>
                        <td data-label="Sources">{c.sources.length}</td>
                        <td>
                          {c.status === "drafted" && c.taxonomy_id && (
                            <a href={`#/taxonomy/open/${encodeURIComponent(c.taxonomy_id)}`} aria-label={`Open taxonomy ${c.name}`}>Open taxonomy</a>
                          )}
                          {(t?.mention_count ?? 0) > 0 && ( // the details endpoint answers 404 for a theme without matched texts
                            <button type="button" className="link-button tracked-toggle" aria-expanded={open === c.candidate_id} aria-label={`Details for ${c.name}`}
                              onClick={() => setOpen(open === c.candidate_id ? null : c.candidate_id)}>Details</button>
                          )}
                        </td>
                      </tr>
                      {open === c.candidate_id && <tr><td colSpan={8}><TrackedThemeDetail candidateId={c.candidate_id} /></td></tr>}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Sectors no taxonomy covers yet</h2>
        {gaps.isError && <p className="error-text" role="alert">The sector gaps could not be loaded: {errorDetail(gaps.error)}</p>}
        {gaps.isPending && <p className="muted loading" role="status">Loading the sector gaps…</p>}
        {gaps.data && (
          <>
            <ul className="plain-list" aria-label="Uncovered sectors">
              {gaps.data.uncovered.map((u) => (
                <li key={u.sector}>{u.sector} <span className="muted">NACE {u.nace2_codes.join(", ")}</span></li>
              ))}
            </ul>
            <p className="status-text">{gaps.data.covered} of {gaps.data.total} sectors covered</p>
          </>
        )}
      </section>
    </>
  );
}
