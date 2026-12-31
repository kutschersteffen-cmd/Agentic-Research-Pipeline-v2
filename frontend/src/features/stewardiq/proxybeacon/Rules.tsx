import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { setLeaveGuard } from "../../../lib/leaveGuard";
import { DISCARD, useConfirm } from "../../../lib/useConfirm";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { useRowPick, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { conditionText } from "./guidelines";
import { policiesApi, policyKeys, rulesPath } from "./policies";
import { RuleForm } from "./RuleForm";
import { errorDetail, voteKeys, votesApi, type Guidelines, type PolicyState, type Rule, type RuleTest, type RulesCheck } from "./votes";
import { LoadError } from "../../../components/LoadError";
import { lastError } from "../../../lib/storing";
import { GAP } from "../../../lib/gap";

/** What a rule applies to, in words: kinds, roles, markets, sectors and dates. */
const appliesTo = (r: Rule): string =>
  [r.kinds.join(", ").replaceAll("_", " "), r.roles?.length ? `role ${r.roles.join(", ")}` : "", r.markets?.length ? `markets ${r.markets.join(", ")}` : "",
    r.sectors?.length ? `sectors ${r.sectors.join(", ")}` : "", r.valid_from || r.valid_to ? `${r.valid_from ?? "…"} to ${r.valid_to ?? "…"}` : ""].filter(Boolean).join(GAP);

const uniqueId = (rules: Rule[], base: string): string => {
  const have = new Set(rules.map((r) => r.rule_id));
  let id = base;
  for (let n = 2; have.has(id); n++) id = `${base}.${n}`;
  return id;
};

export type RulesViewProps = {
  policy: PolicyState; initialVersion?: number | null; canWrite: boolean; categories: string[]; categoryOf: (issueId: string) => string | undefined;
  onSelection: (s: PanelSelection | null) => void; onDirty: (dirty: boolean) => void; dirty: boolean;
};

/** The third view of `#/proxybeacon/policy`: the rules of one guideline version, a table and a form per rule. */
export function RulesView({ policy, initialVersion = null, canWrite, categories, categoryOf, onSelection, onDirty, dirty }: RulesViewProps) {
  const versions = useMemo(() => policy.versions.map((v) => v.version).filter((v) => v > 0), [policy.versions]);
  const newest = useQuery({ queryKey: [...voteKeys.policy, "rules-newest", versions.join(",")], queryFn: () => votesApi.newestWithRules(versions) });
  const [picked, setPicked] = useState<number | null>(initialVersion || null); // version 0, the bundled draft, has no rules
  const [starter, setStarter] = useState<Guidelines | null>(null);
  const chosen = useQuery({ queryKey: [...voteKeys.policy, "version", picked], queryFn: () => votesApi.version(picked ?? 0), enabled: picked != null });
  const facts = useQuery({ queryKey: [...voteKeys.policy, "rule-facts"], queryFn: votesApi.rulesFacts });
  const loadStarter = useMutation({ mutationFn: votesApi.rulesStarter, onSuccess: setStarter });
  const qc = useQueryClient();
  const navigate = useNavigate();

  const factMap = useMemo(() => new Map((facts.data ?? []).map((f) => [f.key, f])), [facts.data]);
  const version = starter ? null : picked ?? newest.data?.version ?? null;
  const content = starter ?? (picked != null ? chosen.data : newest.data?.content) ?? null;
  const { ask, dialog } = useConfirm();
  const pickVersion = (v: number) => {
    const go = () => { onDirty(false); setStarter(null); setPicked(v); };
    if (dirty) ask(DISCARD, go);
    else go();
  };
  const saved = (v: number, own: boolean) => {
    setStarter(null);
    setPicked(v);
    qc.removeQueries({ queryKey: policyKeys.list }); // read again before it is shown: the old list does not know the new version
    void qc.invalidateQueries({ queryKey: voteKeys.policy });
    if (own) navigate(rulesPath(v), { replace: true }); // "Back to the policy" goes to the version of the address
  };

  if (newest.isError || facts.isError) return <LoadError what="The rules" error={newest.error ?? facts.error} />;
  if (newest.isPending || facts.isPending || (picked != null && chosen.isPending)) return <p className="muted loading">Loading the rules…</p>;
  return (
    <>
      {dialog}
      <div className="pb-bar2">
        {versions.length > 0 && (
          <div className="pb-field">
            <label htmlFor="pb-rules-version">Version</label>
            <select id="pb-rules-version" value={version ?? ""} onChange={(e) => pickVersion(Number(e.target.value))}>
              {version == null && <option value="">{starter ? "Draft rules, not saved" : "Pick a version"}</option>}
              {[...versions].reverse().map((v) => <option key={v} value={v}>Version {v}{v === policy.active_version ? ", active" : ""}</option>)}
            </select>
          </div>
        )}
      </div>
      {content?.rules ? (
        <RulesEditor
          key={starter ? "starter" : String(version)} initial={content} version={version} startsDirty={starter != null} canWrite={canWrite} factMap={factMap}
          categories={categories} categoryOf={categoryOf} onSaved={saved} onDirty={onDirty} onSelection={onSelection}
        />
      ) : (
        <section aria-label="No rules yet">
          <p>{content ? `Version ${picked} has no rules.` : "No version has rules yet."} The draft rules cover all 46 draft positions, each with tests, and are not an approved house policy.</p>
          {canWrite
            ? <button type="button" disabled={loadStarter.isPending} aria-busy={loadStarter.isPending} onClick={() => loadStarter.mutate()}>Start from the draft rules</button>
            : <p className="muted">An analyst can start from the draft rules.</p>}
          {loadStarter.isError && <p className="error-text" role="alert">{errorDetail(loadStarter.error)}</p>}
        </section>
      )}
    </>
  );
}

type EditorProps = {
  initial: Guidelines; version: number | null; startsDirty: boolean; canWrite: boolean; factMap: Parameters<typeof RuleForm>[0]["facts"];
  categories: string[]; categoryOf: (issueId: string) => string | undefined; onSaved: (version: number, own: boolean) => void;
  onDirty: (dirty: boolean) => void; onSelection: (s: PanelSelection | null) => void;
};

function RulesEditor({ initial, version, startsDirty, canWrite, factMap, categories, categoryOf, onSaved, onDirty, onSelection }: EditorProps) {
  const [doc, setDoc] = useState<Guidelines>(initial);
  const [dirty, setDirty] = useState(startsDirty);
  const [selected, setSelected] = useState<string | null>(null);
  const [check, setCheck] = useState<RulesCheck | null>(null);
  const edits = useRef(0); // counts the edits: a check that was started before the last edit is out of date
  const run = useMutation({
    mutationFn: async ({ doc: d, at }: { doc: Guidelines; at: number }) => ({ check: await votesApi.rulesCheck(d), at }),
    onSuccess: ({ check: done, at }) => { if (at === edits.current) setCheck(done); },
  });
  const pick = useRowPick();
  const showPanel = useShowPanel();
  const save = useMutation({
    // An own policy is saved as one, so that the server refuses it when somebody saved a newer version meanwhile.
    mutationFn: async (d: Guidelines) => (d.name && version !== null ? policiesApi.save({ name: d.name, from_version: version, limits: {}, content: d }) : (await votesApi.saveVersion(d)).version),
    onSuccess: (v, d) => {
      setLeaveGuard(null); // nothing is lost any more
      setDirty(false);
      onDirty(false);
      onSaved(v, !!d.name && version !== null);
    },
  });
  const failed = lastError(run, save);
  const rules = useMemo(() => doc.rules ?? [], [doc.rules]);
  const tests = useMemo(() => doc.tests ?? [], [doc.tests]);
  const rule = rules.find((r) => r.rule_id === selected) ?? null;

  useEffect(() => {
    onDirty(startsDirty);
  }, [startsDirty, onDirty]);
  const { question } = useLeaveQuestion(dirty, () => onDirty(false)); // before another screen (the sidebar, the palette, back)

  const { mutate, isPending: running } = run;
  const runCheck = useCallback((d: Guidelines) => mutate({ doc: d, at: edits.current }), [mutate]);
  const edit = useCallback((next: Guidelines) => { edits.current += 1; setDoc(next); setDirty(true); onDirty(true); setCheck(null); }, [onDirty]);
  const setRule = useCallback((id: string, patch: Partial<Rule>) => {
    const renamed = patch.rule_id !== undefined && patch.rule_id !== id;
    edit({ ...doc, rules: rules.map((r) => (r.rule_id === id ? { ...r, ...patch } : r)), tests: renamed ? tests.map((t) => (t.rule_id === id ? { ...t, rule_id: patch.rule_id as string } : t)) : tests });
    if (renamed) setSelected(patch.rule_id as string);
  }, [doc, rules, tests, edit]);
  const setTests = useCallback((id: string, own: RuleTest[]) => edit({ ...doc, tests: [...tests.filter((t) => t.rule_id !== id), ...own] }), [doc, tests, edit]);
  const addRule = (r: Rule, own: RuleTest[]) => { edit({ ...doc, rules: [...rules, r], tests: [...tests, ...own] }); setSelected(r.rule_id); showPanel(); };
  const newRule = () => addRule({ rule_id: uniqueId(rules, "new.rule"), issue_id: doc.positions[0]?.issue_id ?? "", level: "house", kinds: ["director_election"], fires_if: null, result: "against", on_missing: "refer", rationale: "" }, []);
  const copyRule = useCallback((r: Rule) => {
    const id = uniqueId(rules, `${r.rule_id}.copy`);
    edit({ ...doc, rules: [...rules, { ...r, rule_id: id }], tests: [...tests, ...tests.filter((t) => t.rule_id === r.rule_id).map((t) => ({ ...t, rule_id: id }))] });
    setSelected(id);
    showPanel();
  }, [doc, rules, tests, edit, showPanel]);
  const deleteRule = useCallback((r: Rule) => { edit({ ...doc, rules: rules.filter((x) => x !== r), tests: tests.filter((t) => t.rule_id !== r.rule_id) }); setSelected(null); }, [doc, rules, tests, edit]);

  const position = doc.positions.find((p) => p.issue_id === rule?.issue_id);
  const selection = useMemo<PanelSelection>(() => ({
    title: rule?.rule_id ?? "Rules", detail: rule ? rule.issue_id : version == null ? "Draft rules, not saved" : `Version ${version}`,
    panes: [{
      id: "rule", label: "Rule",
      content: rule ? (
        <RuleForm
          rule={rule} position={position} positions={doc.positions} facts={factMap} tests={tests} check={check} canEdit={canWrite}
          takenIds={new Set(rules.filter((r) => r !== rule).map((r) => r.rule_id))}
          onRule={(patch) => setRule(rule.rule_id, patch)} onTests={(own) => setTests(rule.rule_id, own.filter((t) => t.rule_id === rule.rule_id))}
          onRun={() => runCheck(doc)} running={running} onCopy={() => copyRule(rule)} onDelete={() => deleteRule(rule)}
        />
      ) : <p className="muted">Pick a rule to see its form.</p>,
    }],
    tabs: {},
  }), [rule, rules, position, doc, tests, factMap, check, canWrite, running, version, setRule, setTests, copyRule, deleteRule, runCheck]);
  useEffect(() => { onSelection(selection); return () => onSelection(null); }, [selection, onSelection]);

  const results = (id: string) => {
    const mine = (check?.tests ?? []).filter((t) => t.rule_id === id);
    return `${check ? mine.filter((t) => t.ok).length : "–"}/${tests.filter((t) => t.rule_id === id).length}`;
  };
  const byCategory = [...categories, ""].map((c) => [c, rules.filter((r) => (categoryOf(r.issue_id) ?? "") === c)] as const).filter(([, list]) => list.length > 0);
  return (
    <>
      {question}
      <p>{version == null ? "Draft rules, not saved." : `Version ${version}.`} {rules.length} rules, {tests.length} tests.{dirty ? " Unsaved changes." : ""}</p>
      <div className="pb-bar2">
        {canWrite && <button type="button" className="secondary" onClick={newRule}>New rule</button>}
        <button type="button" className="secondary" disabled={!canWrite || running} aria-busy={running} onClick={() => runCheck(doc)}>Run all tests</button>
        {canWrite && <button type="button" disabled={save.isPending} aria-busy={save.isPending} onClick={() => save.mutate(doc)}>Save as version</button>}
        {check && <span role="status">{check.errors.length > 0 ? `${check.errors.length} errors` : `${check.tests.filter((t) => t.ok).length} of ${check.tests.length} tests pass`}</span>}
        {failed && <span className="error-text" role="alert">{errorDetail(failed)}</span>}
      </div>
      {check && check.untested.length > 0 && <p className="muted">Not tested yet: {check.untested.map((u) => `${u.rule_id} (${u.needs.join(", ")})`).join("; ")}</p>}
      <div className="pb-tablewrap">
        <table className="pb-positions pb-rules-table" aria-label="Rules">
          <thead><tr><th>Rule</th><th>Level</th><th>Applies to</th><th>Condition</th><th>Result</th><th>Tests</th></tr></thead>
          <tbody>
            {byCategory.flatMap(([category, list]) => [
              <tr key={`c-${category}`}><th colSpan={6} scope="colgroup" className="pb-cat">{category || "Other"}</th></tr>,
              ...list.map((r) => (
                <tr key={r.rule_id} data-row aria-selected={selected === r.rule_id} onClick={() => pick(selected === r.rule_id, () => setSelected(r.rule_id), () => setSelected(null))}>
                  <td><button type="button" className="pb-item" aria-expanded={selected === r.rule_id}>{r.rule_id}</button></td>
                  <td className="muted">{r.level}</td>
                  <td className="muted">{appliesTo(r)}</td>
                  <td>{r.when ? `When ${conditionText(r.when)}: ` : ""}{r.fires_if ? conditionText(r.fires_if) : "always"}</td>
                  <td>{r.result ?? "–"}</td>
                  <td className="pb-key">{results(r.rule_id)}</td>
                </tr>
              )),
            ])}
          </tbody>
        </table>
      </div>
    </>
  );
}
