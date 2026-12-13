import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { apiMessage } from "../lib/apiError";
import { comparedWith, companyName, companyVerdictHref } from "../lib/ratingVerdict";
import { useMe } from "../lib/reviewer";
import { useRatingVersion, type LoadedVersion } from "../lib/useRatingVersion";
import { RatingHead } from "../components/rating/RatingHead";

function Approve({ id, v, loaded }: { id: string; v: number; loaded: LoadedVersion }) {
  const { rating, version, results } = loaded;
  const me = useMe();
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const canApprove = me?.role === "approver";
  const against = comparedWith(rating.versions, v);
  const diff = useQuery({ queryKey: ["rating-diff", id, v, against], queryFn: () => api.ratingDiff(id, v, against!), enabled: against !== null });
  const overrides = results.companies.filter((c) => c.override);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await Promise.all(["rating", "ratings", "rating-results", "rating-diff"].map((k) => client.invalidateQueries({ queryKey: [k] })));
    } catch (e) {
      setError(apiMessage(e));
    }
  }

  return (
    <>
      <div className="rv2-top">
        <h1>{rating.name} <span className="rb-pill">v{v}</span> <span className="rb-pill" data-state={version.status}>{version.status === "ratified" ? "Ratified" : "Draft"}</span></h1>
        {canApprove && version.status === "draft" && <button type="button" onClick={() => void act(() => api.ratifyRating(id, v))}>Ratify v{v}</button>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}

      <section className="rv2-section" aria-labelledby="rv2-changes">
        <h2 id="rv2-changes">{against === null ? "Changes" : `Changes against v${against}`}</h2>
        {against === null && <p className="muted">No ratified version to compare with.</p>}
        {diff.isError && <p className="error-text" role="alert">{apiMessage(diff.error)}</p>}
        {diff.data && diff.data.changed.length === 0 && <p className="muted">No company changes its letter.</p>}
        {diff.data && diff.data.changed.length > 0 && (
          <ul className="rv2-changes">
            {diff.data.changed.map((c) => (
              <li key={c.issuer_ref}><a href={companyVerdictHref(id, v, c.issuer_ref)}>{companyName(c)}</a><span className="mono">{c.from ?? "–"} → {c.to ?? "–"}</span><span className="mono muted">{c.score_from ?? "–"} → {c.score_to ?? "–"}</span></li>
            ))}
          </ul>
        )}
      </section>

      <section className="rv2-section" aria-labelledby="rv2-overrides">
        <h2 id="rv2-overrides">Overrides</h2>
        {overrides.length === 0 ? <p className="muted">No override has been proposed.</p> : (
          <div className="rv2-table">
            <table aria-label="Overrides">
              <thead><tr><th scope="col">Company</th><th scope="col">Calculated</th><th scope="col">Override</th><th scope="col">Reason</th><th scope="col">Proposed by</th><th scope="col">Status</th><th scope="col"><span className="visually-hidden">Decision</span></th></tr></thead>
              <tbody>
                {overrides.map((c) => {
                  const o = c.override!;
                  const mayDecide = canApprove && o.proposed_by !== me?.user_id;
                  const undo = o.status === "proposed" ? "Reject" : "Remove";
                  return (
                    <tr key={c.issuer_ref}>
                      <th scope="row"><a href={companyVerdictHref(id, v, c.issuer_ref)}>{companyName(c)}</a></th>
                      <td className="mono">{c.calc_letter ?? "–"}</td><td className="mono">{o.letter}</td><td>{o.reason}</td><td>{o.proposed_by}</td><td>{o.status}</td>
                      <td>{mayDecide && (
                        <>
                          {o.status === "proposed" && <button type="button" aria-label={`Approve override for ${companyName(c)}`} onClick={() => void act(() => api.approveOverride(id, v, c.issuer_ref))}>Approve</button>}
                          <button type="button" className="secondary" aria-label={`${undo} override for ${companyName(c)}`} onClick={() => void act(() => api.removeOverride(id, v, c.issuer_ref))}>{undo}</button>
                        </>
                      )}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

/** `#/argus/ratings/{id}/v/{v}/approve`: what a version changes, ratifying it, and the overrides waiting for a second person (spec rating-builder-2, slice 4). */
export function RatingApprove({ ratingId, version }: { ratingId: string; version: number }) {
  const read = useRatingVersion(ratingId, version);
  const loaded = "loaded" in read ? read.loaded : null;
  return (
    <section className="scr rv2">
      <RatingHead id={ratingId} v={version} name={loaded?.rating.name ?? null} here="Approve" />
      {"state" in read && read.state === "loading" && <p className="muted" role="status">Loading…</p>}
      {"state" in read && read.state === "old" && <p className="scr-empty">This version uses the older single-level format, which has no approve screen.</p>}
      {"state" in read && typeof read.state === "object" && <p className="error-text" role="alert">{read.state.error}</p>}
      {loaded && <Approve id={ratingId} v={version} loaded={loaded} />}
    </section>
  );
}
