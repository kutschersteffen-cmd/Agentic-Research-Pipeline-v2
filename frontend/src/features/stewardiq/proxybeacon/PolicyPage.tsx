import { useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Modal } from "../../../components/Modal";
import { PanelHideContext, useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { setLeaveGuard } from "../../../lib/leaveGuard";
import { useMe } from "../../../lib/reviewer";
import { RuleForm } from "./RuleForm";
import { nItems, ruleName } from "./reviews";
import { BACKTEST_PATH, limitRows, newRules, policiesApi, policyKeys, policyPath, rulesPath, statusOf, type LimitRow, type Limits, type VotingPolicy } from "./policies";
import { errorDetail, votesApi, type Guidelines, type Rule, type RulesCheck, type RuleTest } from "./votes";

const LEAVE = "Leave this policy? The changed limits are not saved.";

type Props = { policy: VotingPolicy; house: VotingPolicy; newPolicy: PanelSelection | null; onCopy: () => void };

/** One policy: its rules with a limit, next to the house value. The house policy is read-only. */
export function PolicyPage(props: Props) {
  const { policy, house } = props;
  const content = useQuery({ queryKey: policyKeys.content(policy.version), queryFn: () => votesApi.version(policy.version) });
  const base = useQuery({ queryKey: policyKeys.content(house.version), queryFn: () => votesApi.version(house.version) });
  const failed = content.error ?? base.error;
  if (failed) return <p className="pd-state" role="alert">The policy could not be loaded: {errorDetail(failed)}</p>;
  if (!content.data || !base.data) return <p className="pd-state loading">Loading the policy…</p>;
  return <Editor {...props} content={content.data} base={base.data} />;
}

function Editor({ policy, house, content, base, newPolicy, onCopy }: Props & { content: Guidelines; base: Guidelines }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  const own = policy.status !== "active";
  const canEdit = me != null && me.role !== "viewer" && own;
  const [limits, setLimits] = useState<Limits>({});
  const [adding, setAdding] = useState(false);
  const [asking, setAsking] = useState(false);
  const showPanel = useShowPanel();
  const dirty = Object.keys(limits).length > 0;
  const waiting = policy.status === "waiting" && !dirty;
  const check = useQuery({ queryKey: policyKeys.tests(policy.version), queryFn: () => votesApi.rulesCheck(content), enabled: own && (content.rules ?? []).length > 0 });
  const untested = check.data ? testProblem(check.data) : "";

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    setLeaveGuard(() => window.confirm(LEAVE));
    return () => { window.removeEventListener("beforeunload", warn); setLeaveGuard(null); };
  }, [dirty]);

  const { name, version } = policy;
  const go = useCallback(async (to: string, replace = false) => {
    setLeaveGuard(null);
    await qc.invalidateQueries({ queryKey: policyKeys.list });
    void qc.invalidateQueries({ queryKey: policyKeys.comparison });
    navigate(to, { replace });
  }, [qc, navigate]);
  /** The changed limits as a new version of this policy; its number, or this version's when nothing changed. */
  const saved = async (): Promise<number> => (dirty ? policiesApi.save({ name, from_version: version, limits }) : version);
  const save = useMutation({ mutationFn: saved, onSuccess: (v) => go(policyPath(v), true) });
  const test = useMutation({
    mutationFn: async () => {
      if (dirty) return void (await saved()); // saving starts the backtest against the house policy itself
      await policiesApi.compare({ versions: own ? [house.version, version] : [version], against: "own", with_corrections: false });
    },
    onSuccess: () => go(BACKTEST_PATH),
  });
  const release = useMutation({
    mutationFn: async () => {
      const v = await saved();
      try {
        await policiesApi.release(v);
      } catch (e) {
        if (v !== version) await go(policyPath(v), true); // the limits are saved, only the release was refused
        throw e;
      }
      return v;
    },
    onSuccess: (v) => go(policyPath(v), true),
    onSettled: () => setAsking(false),
  });

  const selection = useMemo<PanelSelection | null>(() => (adding ? {
    title: "Add rule", detail: name,
    panes: [{ id: "add-rule", label: "Add rule", content: <AddRule name={name} version={version} content={content} limits={limits} onSaved={(v) => { setAdding(false); void go(policyPath(v), true); }} /> }],
    tabs: {},
  } : newPolicy), [adding, newPolicy, name, version, content, limits, go]);
  useContextSelection(selection);

  const setLimit = (row: LimitRow, value: number) => setLimits((now) => {
    const { [row.parameter]: _, ...rest } = now[row.issue] ?? {};
    const issue = value === row.value ? rest : { ...rest, [row.parameter]: value };
    const { [row.issue]: __, ...others } = now;
    return Object.keys(issue).length > 0 ? { ...others, [row.issue]: issue } : others;
  });
  const busy = save.isPending || test.isPending || release.isPending;
  const error = save.error ?? test.error ?? release.error;
  const rows = limitRows(content);
  const items = policy.numbers ? policy.numbers.decided + policy.numbers.refer : null;
  const leave = () => { if (!dirty || window.confirm(LEAVE)) { setLeaveGuard(null); navigate("/proxybeacon/policy"); } };

  return (
    <>
      <div className="pd-bar">
        <button type="button" className="secondary" onClick={leave}>All policies</button>
        <strong className="pd-company">{name}</strong>
        <span className="pd-quiet">{dirty ? "Draft, not saved" : statusOf(policy, me?.approves_own)}</span>
        {canEdit && (
          <div className="pd-dockrow pd-end">
            <button type="button" className="secondary" disabled={busy} onClick={() => { setAdding(true); showPanel(); }}>Add rule</button>
            <button type="button" className="secondary" disabled={busy || !dirty} aria-busy={busy} onClick={() => save.mutate()}>Save</button>
            <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => test.mutate()}>Backtest</button>
            <button type="button" disabled={busy || waiting || untested !== ""} onClick={() => setAsking(true)}>{waiting ? "Waiting for release" : "Save and send for release"}</button>
          </div>
        )}
        {!own && me != null && me.role !== "viewer" && <div className="pd-dockrow pd-end"><button type="button" onClick={onCopy}>Copy as own policy</button></div>}
      </div>
      <p className="pd-lead pd-above">{own ? "Change a limit or add a rule. Changed limits show the house value next to them." : "The house policy is read-only here. Copy it to try other limits."}</p>
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      {waiting && <p className="pd-note">{me?.approves_own ? "Release it" : "A second person releases it"} in the <a href="#/stewardship/review">Review Queue</a>. Until then the house policy stays active.</p>}
      {check.isError && <p className="error-text" role="alert">The rule tests could not run: {errorDetail(check.error)}</p>}
      {untested && <p className="pd-note pd-need" role="status">This policy cannot be released yet. {untested} <a href={`#${rulesPath(version)}`}>Open the rule tests</a></p>}
      <LimitTable rows={rows} house={limitRows(base)} limits={limits} added={newRules(content, base)} canEdit={canEdit && !busy} onLimit={setLimit} />
      <p className="pd-under">
        {rows.length} rules with a limit. The other rules of the {own ? "" : "house "}policy are yes or no questions and apply unchanged.{" "}
        <a href={`#${rulesPath(version)}`}>All rules and their tests</a>, <a href={`#/proxybeacon/policy?view=guidelines&version=${version}`}>position texts and mandates</a>
      </p>
      {asking && (
        <Modal title="Send for release?" onClose={() => setAsking(false)} compact noClose>
          <p className="pd-ask">“{name}” goes out together with its backtest{items ? ` on ${nItems(items)}` : ""}. {me?.approves_own ? "You release it in the Review Queue." : "A second person has to release it."} Until then the house policy stays active.</p>
          <div className="pd-dockrow">
            <button type="button" disabled={busy} aria-busy={busy} onClick={() => release.mutate()}>Send for release</button>
            <button type="button" className="secondary" onClick={() => setAsking(false)}>Cancel</button>
          </div>
        </Modal>
      )}
    </>
  );
}

type TableProps = { rows: LimitRow[]; house: LimitRow[]; limits: Limits; added: Rule[]; canEdit: boolean; onLimit: (row: LimitRow, value: number) => void };

function LimitTable({ rows, house, limits, added, canEdit, onLimit }: TableProps) {
  const before = new Map(house.map((r) => [`${r.issue}.${r.parameter}`, r.value]));
  if (rows.length + added.length === 0) return <p className="pd-note">This version has no rules yet, only positions. Its recommendations come from the built-in checks.</p>;
  return (
    <div className="pd-scroll" tabIndex={0} role="region" aria-label="Rules with a limit">
      <table className="pd-table pd-limits">
        <thead><tr><th>Rule</th><th>What it does</th><th className="pd-n">Limit</th><th>Unit</th><th>House policy</th></tr></thead>
        <tbody>
          {rows.map((r) => {
            const value = limits[r.issue]?.[r.parameter] ?? r.value;
            const was = before.get(`${r.issue}.${r.parameter}`);
            const changed = was !== undefined && was !== value;
            return (
              <tr key={`${r.issue}.${r.parameter}`} className={changed ? "pd-changed" : undefined}>
                <td>{r.name}</td>
                <td className="pd-quiet">{r.does}</td>
                <td className="pd-n">{canEdit ? <LimitInput name={r.name} value={value} onValue={(v) => onLimit(r, v)} /> : value}</td>
                <td>{r.unit}</td>
                <td className="pd-quiet">{changed && `House: ${was}`}</td>
              </tr>
            );
          })}
          {added.map((r) => <tr key={r.rule_id} className="pd-changed"><td>{ruleName(r.rule_id)}</td><td className="pd-quiet">{r.rationale}</td><td /><td /><td className="pd-quiet">New rule</td></tr>)}
        </tbody>
      </table>
    </div>
  );
}

/** Takes a number when the field is left or Enter is pressed; anything else and a number below 0 are refused and the old number comes back. */
function LimitInput({ name, value, onValue }: { name: string; value: number; onValue: (v: number) => void }) {
  const [text, setText] = useState(String(value));
  const [bad, setBad] = useState(false);
  const take = () => {
    const next = Number(text.replace(",", "."));
    const ok = text.trim() !== "" && Number.isFinite(next) && next >= 0;
    setBad(!ok);
    setText(String(ok ? next : value));
    if (ok) onValue(next);
  };
  return (
    <>
      {bad && <span className="error-text" role="alert">Enter a number, 0 or more. </span>}
      <input type="text" inputMode="decimal" aria-label={name} value={text} onChange={(e) => setText(e.target.value)} onBlur={take} onKeyDown={(e) => { if (e.key === "Enter") take(); }} />
    </>
  );
}

/** Why a policy cannot be released: a rule whose tests fail or that has none; "" when every rule is tested. */
function testProblem({ errors, tests, untested }: RulesCheck): string {
  if (errors.length > 0) return errors.join(" ");
  const failing = [...new Set([...tests.filter((t) => !t.ok).map((t) => t.rule_id), ...untested.map((u) => u.rule_id)])];
  return failing.length > 0 ? `A test is missing or fails for: ${failing.map(ruleName).join(", ")}.` : "";
}

const freeId = (rules: Rule[]): string => {
  const taken = new Set(rules.map((r) => r.rule_id));
  let id = "own.rule";
  for (let n = 2; taken.has(id); n++) id = `own.rule_${n}`;
  return id;
};

type AddProps = { name: string; version: number; content: Guidelines; limits: Limits; onSaved: (version: number) => void };

/** The rule form for a rule that is not in the policy yet; "Add rule" saves the policy with it and the changed limits as a new version. */
function AddRule({ name, version, content, limits, onSaved }: AddProps) {
  const rules = useMemo(() => content.rules ?? [], [content.rules]);
  const [rule, setRule] = useState<Rule>(() => ({
    rule_id: freeId(rules), issue_id: content.positions[0]?.issue_id ?? "", level: "house", kinds: ["director_election"],
    fires_if: { fact: "mandates", op: ">", value: 3 }, result: "against", on_missing: "refer", rationale: "",
  }));
  const [tests, setTests] = useState<RuleTest[]>([]);
  const facts = useQuery({ queryKey: [...policyKeys.list, "facts"], queryFn: votesApi.rulesFacts });
  const factMap = useMemo(() => new Map((facts.data ?? []).map((f) => [f.key, f])), [facts.data]);
  const withRule = (c: Guidelines): Guidelines => ({ ...c, rules: [...(c.rules ?? []), rule], tests: [...(c.tests ?? []), ...tests] });
  const run = useMutation({ mutationFn: () => votesApi.rulesCheck(withRule(content)) });
  const hidePanel = useContext(PanelHideContext);
  const add = useMutation({
    mutationFn: () => policiesApi.save({ name, from_version: version, limits, content: withRule(content) }),
    onSuccess: (v) => { hidePanel(); onSaved(v); },
  });
  const change = (next: () => void) => { run.reset(); next(); };
  if (facts.isError) return <p className="error-text" role="alert">{errorDetail(facts.error)}</p>;
  if (!facts.data) return <p className="pd-quiet loading">Loading the facts…</p>;
  return (
    <>
      <RuleForm
        rule={rule} position={content.positions.find((p) => p.issue_id === rule.issue_id)} positions={content.positions} facts={factMap} tests={tests}
        check={run.data ?? null} canEdit takenIds={new Set(rules.map((r) => r.rule_id))} running={run.isPending} onRun={() => run.mutate()} onTests={(t) => change(() => setTests(t))}
        onRule={(patch) => change(() => {
          setRule((r) => ({ ...r, ...patch }));
          if (patch.rule_id) setTests((all) => all.map((t) => ({ ...t, rule_id: patch.rule_id! })));
        })}
      />
      {(add.error ?? run.error) && <p className="error-text" role="alert">{errorDetail(add.error ?? run.error)}</p>}
      <div className="pd-dockrow"><button type="button" disabled={add.isPending} aria-busy={add.isPending} onClick={() => add.mutate()}>Add rule</button></div>
    </>
  );
}
