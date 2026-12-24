import { useCallback, useContext, useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { PanelHideContext, useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { PolicyBacktest } from "./PolicyBacktest";
import { PolicyPage } from "./PolicyPage";
import { BACKTEST_PATH, HOUSE, inFlight, policiesApi, policyKeys, policyPath, statusOf, type VotingPolicy } from "./policies";
import { errorDetail } from "./votes";

/** `#/proxybeacon/policy`: every policy; `?version=<n>` one of them, `?view=backtest` their comparison. */
export function Policies({ version, view }: { version: number | null; view: string | null }) {
  const list = useQuery({ queryKey: policyKeys.list, queryFn: policiesApi.list });
  const [creating, setCreating] = useState<{ name: string } | null>(null);
  const showPanel = useShowPanel();
  const policies = list.data;
  const create = useCallback((name = "") => { setCreating({ name }); showPanel(); }, [showPanel]);
  const close = useCallback(() => setCreating(null), []);
  const selection = useMemo<PanelSelection | null>(() => (creating && policies ? {
    title: "New policy",
    panes: [{ id: "new-policy", label: "New policy", content: <NewPolicy key={creating.name} name={creating.name} policies={policies} onDone={close} /> }],
    tabs: {},
  } : null), [creating, policies, close]);

  if (list.isPending) return <p className="pd-state loading">Loading policies…</p>;
  if (list.isError) return <p className="pd-state" role="alert">The policies could not be loaded: {errorDetail(list.error)}</p>;
  if (view === "backtest") return <PolicyBacktest policies={list.data} />;
  const open = version === null ? undefined : list.data.find((p) => p.version === version);
  if (open) return <PolicyPage key={open.version} policy={open} house={list.data[0]} newPolicy={selection} onCopy={() => create(`${HOUSE}, copy`)} />;
  return <PolicyList policies={list.data} missing={version} newPolicy={selection} onCreate={() => create()} />;
}

function PolicyList({ policies, missing, newPolicy, onCreate }: { policies: VotingPolicy[]; missing: number | null; newPolicy: PanelSelection | null; onCreate: () => void }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  const canWrite = me != null && me.role !== "viewer";
  useContextSelection(newPolicy);
  const { shown, search } = useListSearch(policies, (p) => `${p.name} ${statusOf(p, me?.approves_own)}`, "Search policies");
  // The numbers come from the newest backtest: read the list again when the one that runs now has ended.
  const latest = useQuery({
    queryKey: policyKeys.comparison,
    queryFn: async () => {
      const newest = await policiesApi.latest();
      if (!inFlight(newest)) void qc.invalidateQueries({ queryKey: policyKeys.list });
      return newest;
    },
    refetchInterval: (q) => (inFlight(q.state.data) ? 2000 : false),
  });
  const items = policies.map((p) => p.numbers).find((n) => n != null);
  const total = items ? items.decided + items.refer : null;
  const counts = policies.some((p) => p.numbers != null); // before the first backtest there is nothing to count
  const limits = policies.some((p) => p.changed_limits.length > 0);
  return (
    <>
      {missing !== null && <p className="pd-note" role="status">Version {missing} is not in use any more. These are the policies of today.</p>}
      <p className="pd-lead">The active house policy gives the recommendation. Define your own policies next to it and test them before {me?.approves_own ? "you release" : "a second person releases"} one.</p>
      <div className="pd-dockrow pd-actions">
        {canWrite && <button type="button" onClick={onCreate}>New policy</button>}
        <button type="button" className="secondary" onClick={() => navigate(BACKTEST_PATH)}>Backtest</button>
      </div>
      {search}
      <div className="pd-scroll scroll-box" tabIndex={0} role="region" aria-label="Policies">
        <table className="pd-table pd-big">
          <thead><tr><th>Policy</th><th>Status</th>{counts && <><th className="pd-n">For</th><th className="pd-n">Against</th><th className="pd-n">Analyst decides</th></>}{limits && <th className="pd-n">Limits changed</th>}<th><span className="visually-hidden">Open</span></th></tr></thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.version} data-row onClick={() => navigate(policyPath(p.version))}>
                <td><strong>{p.name}</strong></td>
                <td>{statusOf(p, me?.approves_own)}</td>
                {counts && (
                  <>
                    <td className="pd-n">{p.numbers?.for ?? "–"}</td>
                    <td className="pd-n">{p.numbers?.against ?? "–"}</td>
                    <td className={p.numbers?.refer ? "pd-n pd-need" : "pd-n"}>{p.numbers?.refer ?? "–"}</td>
                  </>
                )}
                {limits && <td className="pd-n">{p.changed_limits.length || "–"}</td>}
                <td className="pd-n"><button type="button" className="secondary" aria-label={`${p.status === "active" || !canWrite ? "Open" : "Edit"} ${p.name}`} onClick={(e) => { e.stopPropagation(); navigate(policyPath(p.version)); }}>{p.status === "active" || !canWrite ? "Open" : "Edit"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="pd-under">{inFlight(latest.data) ? "The counts appear as soon as the backtest has finished." : total === null ? "The counts appear after the first backtest." : `Counts on the ${total} items with finished research.`}</p>
    </>
  );
}

function NewPolicy({ name: initial, policies, onDone }: { name: string; policies: VotingPolicy[]; onDone: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [name, setName] = useState(initial);
  const [source, setSource] = useState(policies[0].version);
  const [error, setError] = useState("");
  const hidePanel = useContext(PanelHideContext);
  const save = useMutation({
    mutationFn: () => policiesApi.save({ name: name.trim(), from_version: source, limits: {} }),
    onSuccess: async (version) => { await qc.invalidateQueries({ queryKey: policyKeys.list }); hidePanel(); onDone(); navigate(policyPath(version)); },
    onError: (e) => setError(errorDetail(e)),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const same = policies.some((p) => p.name.toLowerCase() === name.trim().toLowerCase());
    const problem = !name.trim() ? "Give the policy a name." : same ? "A policy with this name exists. Choose another name." : "";
    setError(problem);
    if (!problem) save.mutate();
  };
  return (
    <form className="pd-detail" onSubmit={submit}>
      <label className="pd-field">Name<input type="text" maxLength={80} value={name} placeholder="For example Strict pay" aria-invalid={error !== ""} onChange={(e) => setName(e.target.value)} /></label>
      <label className="pd-field">Start from
        <select value={source} onChange={(e) => setSource(Number(e.target.value))}>{policies.map((p) => <option key={p.version} value={p.version}>{p.name}</option>)}</select>
      </label>
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="pd-quiet">The new policy starts with the same rules and limits. The active house policy stays as it is.</p>
      <div className="pd-dockrow"><button type="submit" disabled={save.isPending} aria-busy={save.isPending}>Create policy</button></div>
    </form>
  );
}
