import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { errorDetail } from "../../../../../lib/barrier";
import { useCanEdit } from "../../useCanEdit";
import { impactApi, impactKey, type BondDetail, type CheckState } from "./impactApi";
import { CHECKS, CHECK_STATES, shareText } from "./words";

export const CheckStatus = ({ state }: { state: CheckState }) => <span data-need={state === "person" || undefined}>{CHECK_STATES[state]}</span>;

/** What has to be in order around the bond before its figures can be relied on. Nothing here changes a figure. */
export function BondChecks({ checks, exclusions }: { checks: BondDetail["checks"]; exclusions: BondDetail["exclusions"] }) {
  const found = (exclusions.rows ?? []).filter((r) => r.uses.length > 0);
  return (
    <section aria-labelledby="gbi-checks">
      <h2 id="gbi-checks" className="aprj-sub">Checks around the bond</h2>
      <table className="plain-table gbi-criteria">
        <thead><tr><th scope="col">Check</th><th scope="col">Status</th><th scope="col">Why</th></tr></thead>
        <tbody>{checks.map((c) => <tr key={c.key}><td>{CHECKS[c.key].name}</td><td><CheckStatus state={c.state} /></td><td>{c.note}</td></tr>)}</tbody>
      </table>
      {found.length > 0 && (
        <details className="gbi-line">
          <summary>Uses that point to an excluded activity: {found.length}</summary>
          <p className="muted">EU rules for Paris-aligned benchmarks, 2020/1818, Article 12(1), applied to what the bond pays for. The name of a use only shows where a person has to look.</p>
          <table className="plain-table gbi-criteria">
            <thead><tr><th scope="col">Activity</th><th scope="col">Of the proceeds</th><th scope="col">Uses in the report</th></tr></thead>
            <tbody>{found.map((r) => <tr key={r.point}><td>{r.name}<small className="muted gbo-under">Point ({r.point})</small></td><td>{r.share === null ? "Not stated" : shareText(r.share)}<small className="muted gbo-under">{r.limit ? `A person looks from ${shareText(r.limit)}` : "A person looks at any amount"}</small></td><td>{r.uses.join(", ")}</td></tr>)}</tbody>
          </table>
        </details>
      )}
    </section>
  );
}

/** Whether a person has confirmed that a report belongs to the bond, and the button to do it. */
export function Assignment({ securityId, pool }: { securityId: string; pool: BondDetail["pools"][number] }) {
  const canEdit = useCanEdit();
  const queryClient = useQueryClient();
  const [asked, setAsked] = useState(false);
  const confirm = useMutation({ mutationFn: () => impactApi.confirmReport(securityId, pool.pool_id), onSuccess: () => queryClient.invalidateQueries({ queryKey: impactKey }) });
  if (pool.confirmed_by) return <p className="muted">{pool.confirmed_by} confirmed that this report belongs to the bond in this way.</p>;
  const claim = pool.relation === "older_bond" ? "The report covers an older bond, not this one." : "The report covers this bond.";
  return (
    <div className="gbc-actions">
      <span data-need>Nobody has confirmed yet that this report belongs to the bond.</span>
      {canEdit && !asked && <button type="button" className="btn-ghost" onClick={() => setAsked(true)}>Confirm</button>}
      {canEdit && asked && <><span>{claim} Is that right?</span><button type="button" disabled={confirm.isPending} onClick={() => confirm.mutate()}>Yes, confirm</button><button type="button" className="btn-ghost" onClick={() => setAsked(false)}>Cancel</button></>}
      {confirm.isError && <span className="error-text" role="alert">{errorDetail(confirm.error)}</span>}
    </div>
  );
}
