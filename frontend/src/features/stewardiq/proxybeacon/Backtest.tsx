import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { dateTimeText, errorDetail, pct, saveText, voteKeys, votesApi, type Backtest, type BacktestBlock, type BacktestChange, type PolicyState } from "./votes";

const IN_FLIGHT = ["queued", "running"];
const UNSET = "none";

const parts = (text: string): string[] => text.split(/[,\s]+/).filter(Boolean);
const isYear = (y: number) => Number.isInteger(y) && y >= 1990 && y <= 2100;
const seasonsOf = (text: string): number[] => [...new Set(parts(text).map(Number))].filter(isYear).sort();
const unreadable = (text: string): string[] => parts(text).filter((p) => !isYear(Number(p)));
const share = (v: number | null) => (v == null ? "–" : `${pct(v)} %`);
const agreement = (a: { checked: number; agreement_pct: number | null } | null | undefined) => (a && a.checked > 0 ? `${share(a.agreement_pct)} of ${a.checked}` : "–");

type Row = { label: string; of: (b: BacktestBlock) => string };
/** The rows of a backtest. `vs_votes` holds the votes the run was asked to compare with: the filed votes, or the provider's when the source is a provider. */
const rowsOf = (run: Backtest): Row[] => {
  const byProvider = run.vote_source === "provider";
  const votes = byProvider ? "the provider" : "filed votes";
  return [
    { label: "Items", of: (b) => String(b.items) },
    { label: "Meetings", of: (b) => String(b.meetings) },
    { label: "Refer", of: (b) => share(b.refer_pct) },
    { label: "Against", of: (b) => share(b.against_pct) },
    { label: "Changed items", of: (b) => `${b.changed} in ${b.changed_companies} companies` },
    { label: `Agreement with ${votes}`, of: (b) => agreement(b.vs_votes) },
    ...(byProvider ? [] : [{ label: "Agreement with the provider", of: (b: BacktestBlock) => agreement(b.vs_provider) }]),
    ...(run.baseline_version == null ? [] : [
      { label: "Baseline: refer", of: (b: BacktestBlock) => share(b.baseline?.refer_pct ?? null) },
      { label: "Baseline: against", of: (b: BacktestBlock) => share(b.baseline?.against_pct ?? null) },
      { label: `Baseline: agreement with ${votes}`, of: (b: BacktestBlock) => agreement(b.baseline?.vs_votes) },
    ]),
    { label: "Conflicts", of: (b) => String(b.conflicts.length) },
  ];
};

const csvCell = (v: string | number | null | undefined) => `"${String(v ?? "").replaceAll('"', '""')}"`;
const changesCsv = (changes: BacktestChange[]) =>
  [["item_id", "company", "season", "kind", "from", "to", "rules"], ...changes.map((c) => [c.item_id, c.company, c.season, c.kind, c.from, c.to, c.rule_ids.join(" ")])]
    .map((row) => row.map(csvCell).join(",")).join("\n");

/** One column per season and a total: the numbers of a finished backtest. */
function Results({ run }: { run: Backtest }) {
  const columns = [...Object.entries(run.seasons), ...(run.total ? [["Total", run.total] as const] : [])];
  const withBaseline = run.baseline_version != null;
  return (
    <div className="pb-tablewrap">
      <table className="pb-positions pb-backtest-table" aria-label="Backtest">
        <thead><tr><th>Version {run.version}{withBaseline ? ` against ${run.baseline_version}` : ""}</th>{columns.map(([name]) => <th key={name}>{name}</th>)}</tr></thead>
        <tbody>
          {rowsOf(run).map((r) => (
            <tr key={r.label}><td className="muted">{r.label}</td>{columns.map(([name, block]) => <td key={name} className="pb-key">{r.of(block)}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Changes({ run }: { run: Backtest }) {
  if (run.changes.length === 0) return <p className="muted">No item changed its direction.</p>;
  return (
    <>
      <div className="pb-bar2">
        <h3>Changed items</h3>
        <button type="button" className="secondary" onClick={() => saveText(changesCsv(run.changes), "text/csv", `backtest-${run.backtest_id}.csv`)}>Download CSV</button>
        {run.changes_total > run.changes.length && <span className="muted">The first {run.changes.length} of {run.changes_total}.</span>}
      </div>
      <div className="pb-tablewrap">
        <table className="pb-positions pb-backtest-table" aria-label="Changed items">
          <thead><tr><th>Company</th><th>Item</th><th>Season</th><th>Kind</th><th>From</th><th>To</th><th>Rules</th></tr></thead>
          <tbody>
            {run.changes.map((c) => (
              <tr key={c.item_id}>
                <td>{c.company ?? "–"}</td><td className="pb-key">{c.item_id}</td><td>{c.season}</td><td className="muted">{c.kind.replaceAll("_", " ")}</td>
                <td>{c.from ?? "–"}</td><td>{c.to}</td><td className="muted pb-rules">{c.rule_ids.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Conflicts({ block }: { block: BacktestBlock }) {
  if (block.conflicts.length === 0) return null;
  return (
    <section aria-label="Conflicts">
      <h3>Conflicts</h3>
      <p className="error-text">Two rules decide differently on these items. A version with conflicts cannot be activated.</p>
      <ul>{block.conflicts.map((c) => <li key={c.item_id}>{c.item_id}: {c.rule_ids.join(", ")}</li>)}</ul>
    </section>
  );
}

const statusText = (run: Backtest): string =>
  run.status === "done" ? `Done: ${run.total?.items ?? 0} items` : run.status === "failed" ? `Failed: ${run.error ?? "no reason given"}` : run.status === "queued" ? "Queued…" : "Running…";

/** `#/proxybeacon/policy?view=seasons`: a guideline version run over past seasons, against another version. */
export function BacktestView({ policy, canWrite }: { policy: PolicyState; canWrite: boolean }) {
  const qc = useQueryClient();
  const versions = useMemo(() => [...policy.versions.map((v) => v.version)].sort((a, b) => b - a), [policy.versions]);
  const [version, setVersion] = useState<number>(versions.find((v) => v > 0) ?? policy.active_version);
  const [baseline, setBaseline] = useState<string>(String(policy.active_version === version ? 0 : policy.active_version));
  const [seasons, setSeasons] = useState(String(new Date().getFullYear() - 1));
  const [source, setSource] = useState<"npx" | "provider">("npx");
  const [provider, setProvider] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const providers = useQuery({ queryKey: voteKeys.providers, queryFn: votesApi.providers, enabled: source === "provider" });
  const past = useQuery({ queryKey: voteKeys.backtests(version), queryFn: () => votesApi.backtests(version) });
  const id = picked ?? past.data?.[0]?.backtest_id ?? null;
  const shown = useQuery({
    queryKey: voteKeys.backtest(id ?? ""), queryFn: () => votesApi.backtest(id!), enabled: id != null,
    refetchInterval: (q) => (q.state.data && IN_FLIGHT.includes(q.state.data.status) ? 2000 : false),
  });
  const years = seasonsOf(seasons);
  const start = useMutation({
    mutationFn: () => votesApi.startBacktest({ version, baseline_version: baseline === UNSET ? null : Number(baseline), seasons: years, vote_source: source, provider: source === "provider" ? provider || null : null }),
    onSuccess: ({ backtest_id }) => { setPicked(backtest_id); void qc.invalidateQueries({ queryKey: voteKeys.backtests(version) }); },
  });
  const run = shown.data && shown.data.backtest_id === id ? shown.data : null;
  const total = run?.total ?? null;
  const ended = run != null && !IN_FLIGHT.includes(run.status);
  useEffect(() => { if (ended) void qc.invalidateQueries({ queryKey: voteKeys.backtests(version) }); }, [ended, id, version, qc]); // the list says "queued" until it is read again
  const unread = unreadable(seasons);
  const ready = canWrite && years.length > 0 && !start.isPending && (source === "npx" || provider !== "");

  return (
    <section aria-label="Backtest">
      <p className="muted">Tune on earlier seasons, then check once on the latest season.</p>
      <div className="pb-bar2">
        <div className="pb-field"><label htmlFor="bt-version">Version</label>
          <select id="bt-version" value={version} onChange={(e) => { setVersion(Number(e.target.value)); setPicked(null); if (e.target.value === baseline) setBaseline(UNSET); }}>
            {versions.map((v) => <option key={v} value={v}>Version {v}{v === policy.active_version ? " · active" : ""}</option>)}
          </select>
        </div>
        <div className="pb-field"><label htmlFor="bt-baseline">Baseline</label>
          <select id="bt-baseline" value={baseline} onChange={(e) => setBaseline(e.target.value)}>
            <option value={UNSET}>No baseline</option>
            {versions.filter((v) => v !== version).map((v) => <option key={v} value={v}>Version {v}{v === policy.active_version ? " · active" : ""}</option>)}
          </select>
        </div>
        <div className="pb-field"><label htmlFor="bt-seasons">Seasons</label><input id="bt-seasons" value={seasons} onChange={(e) => setSeasons(e.target.value)} placeholder="2024, 2025" /></div>
        <div className="pb-field"><label htmlFor="bt-source">Votes to compare with</label>
          <select id="bt-source" value={source} onChange={(e) => setSource(e.target.value as "npx" | "provider")}>
            <option value="npx">Filed votes (N-PX)</option><option value="provider">A provider's recommendations</option>
          </select>
        </div>
        {source === "provider" && (
          <div className="pb-field"><label htmlFor="bt-provider">Provider</label>
            <select id="bt-provider" value={provider} onChange={(e) => setProvider(e.target.value)}>
              <option value="">Pick a provider</option>
              {(providers.data ?? []).map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          </div>
        )}
        <button type="button" disabled={!ready || start.isPending} aria-busy={start.isPending} onClick={() => start.mutate()}>Start backtest</button>
      </div>
      {years.length === 0 && <p className="muted">Name at least one season, such as 2025.</p>}
      {unread.length > 0 && <p className="error-text" role="alert">Not a season, left out: {unread.join(", ")}. Seasons are years from 1990 to 2100.</p>}
      {start.isError && <p className="error-text" role="alert">{errorDetail(start.error)}</p>}
      {past.isError && <p className="error-text" role="alert">{errorDetail(past.error)}</p>}
      {(past.data?.length ?? 0) > 0 && (
        <div className="pb-field"><label htmlFor="bt-past">Earlier backtests of version {version}</label>
          <select id="bt-past" value={id ?? ""} onChange={(e) => setPicked(e.target.value)}>
            {past.data!.map((b) => <option key={b.backtest_id} value={b.backtest_id}>{dateTimeText(b.created_at)} · seasons {b.years.join(", ")} · {b.status}</option>)}
          </select>
        </div>
      )}
      {run && <p role="status">{statusText(run)}</p>}
      {run?.status === "done" && total && (
        <>
          <Results run={run} />
          <Conflicts block={total} />
          <Changes run={run} />
        </>
      )}
    </section>
  );
}
