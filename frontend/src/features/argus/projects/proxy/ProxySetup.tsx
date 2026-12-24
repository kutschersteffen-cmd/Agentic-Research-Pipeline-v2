import "./proxy.css";
import { useRef } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { conditionText } from "../../../stewardiq/proxybeacon/guidelines";
import { policiesApi, policyPath } from "../../../stewardiq/proxybeacon/policies";
import { DIRECTION, FACT, factName, ruleName } from "../../../stewardiq/proxybeacon/reviews";
import { errorDetail, voteKeys, votesApi, type Guidelines, type Rule } from "../../../stewardiq/proxybeacon/votes";
import { SearchList } from "../SearchList";
import { useMeetingsChanged } from "./meetings";
import { Icon } from "../../../../components/Icon";

/** A rule's condition in words, with the limit of the active version in place of the parameter's name. */
function whenText(rule: Rule, content: Guidelines): string {
  const parameters = content.positions.find((p) => p.issue_id === rule.issue_id)?.parameters ?? {};
  const limit = (name: string) => name.split(".").reduce<unknown>((v, key) => (v as Record<string, unknown> | undefined)?.[key], parameters);
  return conditionText(rule.fires_if)
    .replace(/parameter ([\w.]+)/g, (_, name: string) => String(limit(name) ?? "not set"))
    .replace(/\b[a-z][a-z0-9_]*\b/g, (word) => (word.includes("_") || word in FACT ? factName(word) : word));
}

/** Setup, `Guidelines`: the active voting policy with its rules. Proxy Desk changes it, this page only shows it. */
export function GuidelinesPart() {
  const policy = useQuery({ queryKey: voteKeys.policy, queryFn: votesApi.policy });
  if (policy.isError) return <p className="error-text" role="alert">The guidelines could not be loaded: {errorDetail(policy.error)}</p>;
  if (!policy.data) return <p className="muted loading" role="status">Loading…</p>;
  const { active, active_version: version } = policy.data;
  return (
    <>
      <p><strong>{active.name ?? "House policy"}</strong> <span className="muted">Version {version}, always the current one</span></p>
      {!active.rules?.length ? <p className="muted">This version has no rules yet.</p> : (
        <SearchList label="Rules" items={active.rules} text={(r) => `${ruleName(r.rule_id)} ${whenText(r, active)}`}>
          {(shown) => (
            <table className="plain-table">
              <thead><tr><th scope="col">Rule</th><th scope="col">When</th><th scope="col">Then</th></tr></thead>
              <tbody>{shown.map((r) => <tr key={r.rule_id}><td className="pxu-wrap"><strong>{ruleName(r.rule_id)}</strong></td><td className="pxu-wrap">{whenText(r, active)}</td><td>{DIRECTION[r.result ?? ""] ?? "–"}</td></tr>)}</tbody>
            </table>
          )}
        </SearchList>
      )}
      <p className="muted">Limits are changed in Proxy Desk. <a href={`#${policyPath(version)}`}>Open the policy</a></p>
    </>
  );
}

/** Setup, `Voting provider`: the file with a provider's recommendations, for comparison only. */
export function ProviderPart({ disabled }: { disabled: boolean }) {
  const changed = useMeetingsChanged();
  const providers = useQuery({ queryKey: voteKeys.providers, queryFn: votesApi.providers });
  const input = useRef<HTMLInputElement>(null);
  const load = useMutation({ mutationFn: policiesApi.loadProvider, onSuccess: () => changed() });
  return (
    <>
      {providers.isError && <p className="error-text" role="alert">The providers could not be loaded: {errorDetail(providers.error)}</p>}
      {providers.data && <p>{providers.data.length ? `Received from ${providers.data.join(", ")}.` : "No file yet. Until one arrives, the comparison shows “Not received”."}</p>}
      {!disabled && <><input ref={input} type="file" accept=".csv" className="visually-hidden" aria-label="Provider file" tabIndex={-1}
        onChange={(e) => { const file = e.target.files?.[0]; if (file) load.mutate(file); e.target.value = ""; }} />
      <div className="row-actions"><button type="button" className="secondary" disabled={load.isPending} aria-busy={load.isPending} onClick={() => input.current?.click()}><Icon name="Upload" />Upload a file</button></div>
      <p className="muted">CSV with the columns provider, isin, meeting_date, proposal_text and recommendation. It is stored at once, without Save.</p></>}
      {load.isSuccess && <p role="status">{load.data}</p>}
      {load.isError && <p className="error-text" role="alert">{errorDetail(load.error)}</p>}
    </>
  );
}
