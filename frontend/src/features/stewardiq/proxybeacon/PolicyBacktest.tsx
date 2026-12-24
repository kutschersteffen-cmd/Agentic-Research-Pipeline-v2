import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { nItems } from "./reviews";
import { inFlight, policiesApi, policyKeys, type ComparisonIn, type PolicyComparison, type VotingPolicy } from "./policies";
import { errorDetail, voteKeys, votesApi } from "./votes";
import { VoteWord } from "./VoteWord";
import { LoadError } from "../../../components/LoadError";

const AGREES: Record<PolicyComparison["against"], string> = { own: "our votes", provider: "the provider", fund: "the index fund" };
const VOTE: Record<PolicyComparison["against"], string> = { own: "Our vote", provider: "Provider", fund: "Index fund" };
const MAX = 5; // policies in one backtest

/** What a comparison was asked for, as the body that asks for it again. */
const requestOf = (c: PolicyComparison): ComparisonIn => ({ versions: c.requested, against: c.against, provider: c.provider, with_corrections: c.with_corrections });

/** `#/proxybeacon/policy?view=backtest`: policies side by side on every item with finished research. Shows the newest comparison, so the
 * result is still here after leaving the page; every change of the controls starts a new one. */
export function PolicyBacktest({ policies }: { policies: VotingPolicy[] }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  const canRun = me != null && me.role !== "viewer";
  const newest = useQuery({ queryKey: policyKeys.comparison, queryFn: policiesApi.latest, refetchInterval: (q) => (inFlight(q.state.data) ? 1500 : false) });
  const providers = useQuery({ queryKey: voteKeys.providers, queryFn: votesApi.providers });
  const run = useMutation({
    mutationFn: policiesApi.compare,
    onSuccess: async () => { await qc.invalidateQueries({ queryKey: policyKeys.comparison }); void qc.invalidateQueries({ queryKey: policyKeys.list }); },
  });
  if (newest.isPending) return <p className="pd-state loading">Loading the backtest…</p>;
  if (newest.isError) return <LoadError what="The backtest" error={newest.error} className="pd-state" />;
  const shown = newest.data;
  const asked: ComparisonIn = run.isPending ? run.variables : shown ? requestOf(shown) : { versions: [policies[0].version], against: "own", provider: null, with_corrections: false };
  const busy = run.isPending || inFlight(shown);
  const start = (change: Partial<ComparisonIn>) => {
    const next = { ...asked, ...change };
    const today = next.versions.filter((v) => policies.some((p) => p.version === v)); // a policy saved again since has a newer version
    run.mutate({ ...next, versions: today.length > 0 ? today : [policies[0].version] });
  };
  const toggle = (version: number, on: boolean) => start({ versions: on ? [...asked.versions, version] : asked.versions.filter((v) => v !== version) });
  const pickVotes = (value: string) => (value.startsWith("provider:") ? start({ against: "provider", provider: value.slice("provider:".length) }) : start({ against: value as "own" | "fund", provider: null }));
  const off = !canRun || busy;

  return (
    <>
      <div className="pd-bar">
        <button type="button" className="secondary" onClick={() => navigate("/proxybeacon/policy")}>All policies</button>
        <strong className="pd-company">Backtest</strong>
        <div className="pd-dockrow pd-end">
          <label className="pd-inline">Compare with
            <select value={asked.against === "provider" ? `provider:${asked.provider}` : asked.against} disabled={off} onChange={(e) => pickVotes(e.target.value)}>
              <option value="own">Our votes</option>
              {(providers.data ?? []).map((p) => <option key={p} value={`provider:${p}`}>Provider {p}</option>)}
              {(providers.data ?? []).length === 0 && <option value="none" disabled>Provider, no file loaded</option>}
              <option value="fund">Index fund votes</option>
            </select>
          </label>
          <button type="button" disabled={off} aria-busy={busy} onClick={() => start({})}>{shown ? "Run again" : "Run backtest"}</button>
        </div>
      </div>
      <div className="pd-choices" role="group" aria-label="Policies to test">
        {policies.map((p) => {
          const on = asked.versions.includes(p.version);
          return <label key={p.version}><input type="checkbox" checked={on} disabled={off || (on ? asked.versions.length === 1 : asked.versions.length >= MAX)} onChange={(e) => toggle(p.version, e.target.checked)} />{p.name}</label>;
        })}
        <label className="pd-end"><input type="checkbox" checked={asked.with_corrections ?? false} disabled={off} onChange={(e) => start({ with_corrections: e.target.checked })} />Count the open corrections to facts as done</label>
      </div>
      {run.isError && <p className="error-text" role="alert">{errorDetail(run.error)}</p>}
      {busy ? (
        <div className="pd-state" role="status">
          <p className="pd-running loading">Testing {asked.versions.length} {asked.versions.length === 1 ? "policy" : "policies"} on every item with finished research…</p>
          <p className="pd-quiet">You can leave this page. The result stays here.</p>
        </div>
      ) : !shown ? (
        <p className="pd-state">No backtest yet. {canRun ? "Choose the policies and run it." : "An analyst can run it."}</p>
      ) : shown.status === "failed" ? (
        <p className="pd-state" role="alert">The backtest failed: {shown.error ?? "no reason given"}</p>
      ) : <Result comparison={shown} nameOf={(v) => policies.find((p) => p.version === v)?.name ?? `Version ${v}`} />}
    </>
  );
}

function Result({ comparison: c, nameOf }: { comparison: PolicyComparison; nameOf: (version: number) => string }) {
  const [onlyDifferent, setOnlyDifferent] = useState(false);
  const rows = c.items.filter((i) => !onlyDifferent || new Set(Object.values(i.directions)).size > 1);
  const { shown, search } = useListSearch(rows, (i) => `${i.description} ${i.company_name}`, "Search items");
  const tested = c.years.filter((y) => y.researched_items > 0).map((y) => y.year).sort();
  return (
    <>
      <p className="pd-say">
        {c.versions.map((v) => <span key={v.version} className="pd-line">{nameOf(v.version)} decides {v.decided} of {nItems(c.items_total)} and agrees with {AGREES[c.against]} on {v.compared === v.decided ? v.agree : `${v.agree} of ${v.compared}`}.</span>)}
      </p>
      <div className="pd-legend"><span data-vote="for">For</span><span data-vote="against">Against</span>{c.versions.some((v) => v.abstain) && <span data-vote="abstain">Abstain</span>}<span data-vote="refer">Analyst decides</span></div>
      <div className="pd-bars">
        {c.versions.map((v) => (
          <div key={v.version}>
            <span>{nameOf(v.version)}</span>
            <div>{(["for", "against", "abstain", "refer"] as const).map((d) => v[d] > 0 && <span key={d} data-vote={d} style={{ flexGrow: v[d] }}>{v[d]}</span>)}</div>
          </div>
        ))}
      </div>
      {c.left_out > 0 && <p className="pd-quiet">{c.left_out} corrections contradict each other and are left out.</p>}
      <div className="pd-head">
        <div>
          <h2>Item by item</h2>
          <p className="pd-quiet">{tested.length > 0 && `${tested.join(", ")} ${tested.length === 1 ? "season" : "seasons"}. `}A dot in outline means an analyst has to decide. Withhold counts as against.</p>
        </div>
        <div className="pd-filter" role="group" aria-label="Items shown">
          <button type="button" className="secondary" aria-pressed={!onlyDifferent} onClick={() => setOnlyDifferent(false)}>All items</button>
          <button type="button" className="secondary" aria-pressed={onlyDifferent} onClick={() => setOnlyDifferent(true)}>Only where policies differ</button>
        </div>
      </div>
      {rows.length === 0 ? <p className="pd-quiet">{onlyDifferent ? "The chosen policies decide every item in the same way." : "No item has finished research yet."}</p> : (
        <>
          {search}
          <div className="pd-scroll pd-ten" tabIndex={0} role="region" aria-label="Item by item">
            <table className="pd-table pd-big">
              <thead><tr><th>Item</th>{c.versions.map((v) => <th key={v.version}>{nameOf(v.version)}</th>)}<th>{VOTE[c.against]}{c.provider && ` ${c.provider}`}</th></tr></thead>
              <tbody>
                {shown.map((i) => (
                  <tr key={i.item_id}>
                    <td>{i.description}<span className="pd-quiet pd-line">{i.company_name}</span></td>
                    {c.versions.map((v) => <td key={v.version}><VoteWord direction={i.directions[v.version]} /></td>)}
                    <td><VoteWord direction={i.vote} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {c.items_total > c.items.length && <p className="pd-under">The newest {c.items.length} of {nItems(c.items_total)}.</p>}
      <h2 className="pd-above">Coverage</h2>
      <div className="pd-scroll">
        <table className="pd-table">
          <thead><tr><th>Season</th><th className="pd-n">Our items</th><th className="pd-n">With research</th><th>Tested</th></tr></thead>
          <tbody>
            {c.years.map((y) => (
              <tr key={y.year}>
                <td>{y.year}</td><td className="pd-n">{y.own_items.toLocaleString("en-US")}</td><td className="pd-n">{y.researched_items.toLocaleString("en-US")}</td>
                <td className={y.researched_items ? undefined : "pd-need"}>{y.researched_items ? "Yes" : "Needs research from Argus first"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
