import { useState } from "react";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { useIssuerNeeds } from "./companyQueries";

type Issuer = S["IssuerNeed"];

const FILTERS: [id: string, label: string, test: (i: Issuer) => boolean][] = [
  ["all", "All issuers", () => true],
  ["needs", "Needs action", (i) => i.needs > 0],
  ["escalated", "Escalated", (i) => i.stage >= 2],
  ["unengaged", "Unengaged", (i) => !i.engaged],
];

/** `1.2 Mt`; below 0.1 Mt in kt, below 1 kt in t. */
const emissions = (t: number): string => (t >= 100_000 ? `${(t / 1e6).toFixed(1)} Mt` : t >= 1_000 ? `${Math.round(t / 1e3)} kt` : `${Math.round(t)} t`);

/** The issuers of the Stewardship pane (spec company-360, slice 4): the companies of this year's engagement list and those with a topic,
 * with the number of needs in amber and the financed emissions. A click opens the company's Stewardship tab. */
export function IssuerPane({ hash }: { hash: string }) {
  const issuers = useIssuerNeeds();
  const [filter, setFilter] = useState("all");
  const rows = issuers.data ?? [];
  // Searched before it is filtered, so that the field stays where it is when the filter leaves few rows.
  const { shown, search } = useListSearch(rows, (i) => i.name, "Search issuers", true);
  const test = FILTERS.find(([id]) => id === filter)![2];
  const visible = shown.filter(test);
  return (
    <>
      <h3>Issuers ({rows.length})</h3>
      <div className="st-filter" role="group" aria-label="Show">
        {FILTERS.map(([id, label]) => <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>)}
      </div>
      {search}
      {issuers.isPending && <p className="wb-list-note" role="status">Loading…</p>}
      {issuers.isError && <p className="wb-list-note" role="alert">The issuers could not be read.</p>}
      {issuers.isSuccess && rows.length === 0 && <p className="wb-list-note">No issuer yet.</p>}
      {issuers.isSuccess && rows.length > 0 && visible.length === 0 && <p className="wb-list-note">Nothing matches.</p>}
      {visible.length > 0 && (
        <div className="scroll-box co-issuers" tabIndex={0} role="region" aria-label="Issuers">
          <ul>
            {visible.map((i) => {
              const href = `#/companies/${encodeURIComponent(i.company_uuid)}/stewardship`;
              return (
                <li key={i.company_uuid}>
                  <a href={href} aria-current={hash.startsWith(`#/companies/${i.company_uuid}/stewardship`) ? "page" : undefined}>
                    <span className="co-issuer-name">{i.name}</span>
                    {i.needs > 0 && <b className="st-late" title="Needs action">{i.needs}</b>}
                    {i.financed_t != null && <span className="wb-count-text">{emissions(i.financed_t)}</span>}
                  </a>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </>
  );
}
