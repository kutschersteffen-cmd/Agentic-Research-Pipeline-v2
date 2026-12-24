import { useCallback, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Icon } from "../../../components/Icon";
import { Modal } from "../../../components/Modal";
import { setLeaveGuard } from "../../../lib/leaveGuard";
import { useDebounced } from "../../../lib/useDebounced";
import { useMe } from "../../../lib/reviewer";
import { ChangeBar } from "./engine/ChangeBar";
import { Criteria } from "./engine/Criteria";
import { CriterionDialog } from "./engine/CriterionDialog";
import { NewRule } from "./engine/NewRule";
import { PolicyCards } from "./engine/PolicyCards";
import { PolicyDialog } from "./engine/PolicyDialog";
import { RuleEditor } from "./engine/RuleEditor";
import { RuleList } from "./engine/RuleList";
import { engineApi, engineKeys } from "./engine/api";
import type { CriterionRow, GroupId } from "./engine/labels";
import { testProblem } from "./engine/release";
import { changedRules, clone, groupOf, isOn, nameOfRule, ownId, ownPosition, putBack, rulesOf, withRule, withoutRule, type Content, type Ctx } from "./engine/rule";
import { Choice } from "./engine/ui";
import { BACKTEST_PATH, HOUSE, HOUSE_DRAFT, policiesApi, policyKeys, rulesPath, type VotingPolicy } from "./policies";
import { setViewedPolicy, useViewedPolicyName, viewedPolicy } from "./policyViewed";
import { nItems, reviewKeys, reviewsApi, type ResearchedMeeting } from "./reviews";
import { errorDetail, votesApi, type Position, type Rule } from "./votes";

const LEAVE = "Leave the Voting Policy Engine? The changes are not saved as a version.";

/** `#/proxybeacon/policy`: the policies as cards, the rules of the one being viewed, its criteria. `?version=<n>` views that policy. */
export function PolicyEngine({ version }: { version: number | null }) {
  const list = useQuery({ queryKey: policyKeys.list, queryFn: policiesApi.list });
  const criteria = useQuery({ queryKey: engineKeys.criteria, queryFn: engineApi.criteria });
  const meetings = useQuery({ queryKey: reviewKeys.meetings, queryFn: reviewsApi.meetings });
  const failed = list.error ?? criteria.error ?? meetings.error;
  if (failed) return <p className="pd-state" role="alert">The policies could not be loaded: {errorDetail(failed)}</p>;
  if (!list.data || !criteria.data || !meetings.data) return <p className="pd-state loading">Loading policies…</p>;
  return <Engine policies={list.data} rows={criteria.data} meetings={meetings.data.meetings} version={version} />;
}

type Dialog = { kind: "policy"; mode: "new" | "copy" | "rename"; from: VotingPolicy } | { kind: "new-rule" } | { kind: "release" }
  | { kind: "rule"; rule: Rule; isNew: boolean; positions: Position[] };
/** The dialog for a new criterion stands on top of whatever is open, so a rule being edited stays as it is. */
type NewCriterion = { done: (key: string, type: string, use: boolean) => void; offerRule: boolean };
type Undo = { text: string; run: () => Promise<unknown> | void };

function Engine({ policies, rows, meetings, version }: { policies: VotingPolicy[]; rows: CriterionRow[]; meetings: ResearchedMeeting[]; version: number | null }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useMe();
  const canWrite = me != null && me.role !== "viewer";
  const name = useViewedPolicyName();
  // Two cards can share a name (one waits for release, a newer draft follows), so a clicked card is remembered by version.
  const [pick, setPick] = useState<number | null>(null);
  const viewing = (version === null ? policies.find((p) => p.version === pick) : undefined) ?? viewedPolicy(policies, version === null ? name : policies.find((p) => p.version === version)?.name ?? name);
  const house = policies[0];
  const own = viewing.status !== "active";
  const base = useQuery({ queryKey: policyKeys.content(viewing.version), queryFn: () => votesApi.version(viewing.version) });
  const [drafts, setDrafts] = useState<Record<number, Content>>({});
  const [tab, setTab] = useState<"rules" | "criteria">("rules");
  const [query, setQuery] = useState("");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [criterion, setCriterion] = useState<NewCriterion | null>(null);
  const [undo, setUndo] = useState<Undo | null>(null);
  const [error, setError] = useState("");

  useEffect(() => { if (version !== null) { const p = policies.find((x) => x.version === version); if (p) setViewedPolicy(p.name); } }, [version, policies]);

  const current: Content | undefined = drafts[viewing.version] ?? base.data;
  const setDraft = useCallback((c: Content) => setDrafts((d) => ({ ...d, [viewing.version]: c })), [viewing.version]);
  const changed = useMemo(() => (base.data && drafts[viewing.version] ? changedRules(base.data, drafts[viewing.version]) : []), [base.data, drafts, viewing.version]);
  const dirty = changed.length > 0;
  const ctx = useMemo<Ctx>(() => ({ rows: new Map(rows.map((r) => [r.key, r])), positions: current?.positions ?? [] }), [rows, current]);
  const definitions = useMemo(() => rows.flatMap((r) => (r.definition ? [r.definition] : [])), [rows]);
  const refresh = useCallback(() => Promise.all([qc.invalidateQueries({ queryKey: policyKeys.list }), qc.invalidateQueries({ queryKey: engineKeys.criteria })]), [qc]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    setLeaveGuard(() => window.confirm(LEAVE));
    return () => { window.removeEventListener("beforeunload", warn); setLeaveGuard(null); };
  }, [dirty]);

  // What the changes do to the recommendations of the researched meetings, worked out on the server without storing anything.
  const asked = useDebounced(dirty && current ? current : null, 400);
  const effect = useQuery({
    queryKey: [...engineKeys.criteria, "effect", viewing.version, JSON.stringify(asked)],
    queryFn: () => engineApi.evaluations({ ...(asked as Content), criteria: [...(asked?.criteria ?? []), ...definitions.filter((d) => !(asked?.criteria as { key: string }[] | undefined)?.some((c) => c.key === d.key))] }, viewing.version),
    enabled: dirty && asked !== null,
    retry: false,
  });

  const save = useMutation({
    mutationFn: async () => {
      const target = own ? viewing.name : HOUSE_DRAFT;
      const saved = await policiesApi.save({ name: target, from_version: viewing.version, limits: {}, content: current as unknown as Record<string, unknown>, generate_tests: true });
      return { saved, target };
    },
    onSuccess: async ({ target }) => {
      setDrafts((d) => { const { [viewing.version]: _gone, ...rest } = d; return rest; });
      setViewedPolicy(target);
      setPick(null);
      qc.removeQueries({ queryKey: policyKeys.list });
      await refresh();
      void qc.invalidateQueries({ queryKey: policyKeys.comparison });
      navigate("/proxybeacon/policy", { replace: true });
    },
  });

  const noRules = current !== undefined && rulesOf(current).length === 0 && !own && !dirty;
  const starter = useMutation({ mutationFn: votesApi.rulesStarter, onSuccess: (c) => setDraft(c) });
  const examples = useMutation({ mutationFn: engineApi.examples, onSuccess: refresh, onError: (e) => setError(errorDetail(e)) });

  const check = useQuery({ queryKey: policyKeys.tests(viewing.version), queryFn: () => votesApi.rulesCheck(base.data as Content), enabled: own && rulesOf(base.data ?? { positions: [] }).length > 0 });
  const problem = dirty ? "Save the changes first." : viewing.status === "waiting" ? "" : check.data ? testProblem(check.data, new Set(rulesOf(base.data ?? { positions: [] }).filter((r) => !isOn(r)).map((r) => r.rule_id))) : "";
  const backtest = useMutation({
    mutationFn: () => policiesApi.compare({ versions: [house.version, viewing.version], against: "own", with_corrections: false }),
    onSuccess: async () => { await qc.invalidateQueries({ queryKey: policyKeys.comparison }); navigate(BACKTEST_PATH); },
  });
  const release = useMutation({
    mutationFn: () => policiesApi.release(viewing.version),
    onSuccess: refresh,
    onError: (e) => setError(errorDetail(e)),
    onSettled: () => setDialog(null),
  });

  const choose = (p: VotingPolicy) => { setViewedPolicy(p.name); setPick(p.version); setError(""); };
  const hide = async (p: VotingPolicy) => {
    try {
      await engineApi.hide(p.version);
      if (p.version === viewing.version) setViewedPolicy(HOUSE);
      setUndo({ text: `Policy "${p.name}" deleted.`, run: async () => { await engineApi.restore(p.version); setViewedPolicy(p.name); await refresh(); } });
      setError("");
      await refresh();
    } catch (e) { setError(errorDetail(e)); }
  };

  const takenIds = useMemo(() => [...rulesOf(current ?? { positions: [] }).map((r) => r.rule_id), ...(current?.positions ?? []).map((p) => p.issue_id)], [current]);
  const editRule = (rule: Rule) => setDialog({ kind: "rule", rule, isNew: false, positions: current?.positions ?? [] });
  const copyRule = (r: Rule) => {
    if (!current) return;
    const copyName = `${nameOfRule(r)} (copy)`;
    const id = ownId(copyName, takenIds);
    const group = groupOf(r, current.positions);
    const rule: Rule = { ...clone(r), rule_id: id, issue_id: id, level: "house", name: copyName };
    const old = current.positions.find((p) => p.issue_id === r.issue_id);
    const position: Position = { ...(old ? clone(old) : ownPosition(rule, group)), issue_id: id, required: false, group };
    setDraft(withRule(current, rule, [...current.positions, position]));
  };
  const deleteRule = (r: Rule) => {
    if (!current) return;
    const at = viewing.version;
    const index = rulesOf(current).findIndex((x) => x.rule_id === r.rule_id);
    const tests = (current.tests ?? []).filter((t) => t.rule_id === r.rule_id);
    const required = current.positions.find((p) => p.issue_id === r.issue_id)?.required ?? false;
    setDraft(withoutRule(current, r.rule_id));
    setUndo({ text: `Rule "${nameOfRule(r)}" deleted.`, run: () => setDrafts((d) => { const c = d[at] ?? base.data; return c ? { ...d, [at]: putBack(c, r, index, tests, required) } : d; }) });
  };
  const applyRule = (rule: Rule, positions: Position[], group: GroupId) => {
    if (!current) return;
    setDraft(withRule(current, rule, rule.rule_id.startsWith("own.") ? positions.map((p) => (p.issue_id === rule.issue_id ? { ...p, group } : p)) : positions));
    setDialog(null);
  };

  const leave = (to: string) => { if (!dirty || window.confirm(LEAVE)) { setLeaveGuard(null); navigate(to); } };
  const waiting = viewing.status === "waiting";
  const more = (
    <details className="pe-more">
      <summary><Icon name="Settings" />More</summary>
      <div role="menu">
        <a role="menuitem" href={`#${rulesPath(viewing.version)}`} onClick={(e) => { e.preventDefault(); leave(rulesPath(viewing.version)); }}>Rule tests</a>
        <a role="menuitem" href={`#/proxybeacon/policy?view=guidelines&version=${viewing.version}`} onClick={(e) => { e.preventDefault(); leave(`/proxybeacon/policy?view=guidelines&version=${viewing.version}`); }}>Position texts and mandates</a>
        <a role="menuitem" href="#/proxybeacon/policy?view=seasons" onClick={(e) => { e.preventDefault(); leave("/proxybeacon/policy?view=seasons"); }}>Seasons</a>
      </div>
    </details>
  );

  return (
    <div className="pe-page">
      <PolicyCards
        policies={policies} viewing={viewing} canWrite={canWrite} changed={dirty} onChoose={choose} examples={policies.length === 1 && house.rules_total > 0}
        onCopy={(p) => setDialog({ kind: "policy", mode: "copy", from: p })} onRename={(p) => setDialog({ kind: "policy", mode: "rename", from: p })} onDelete={(p) => void hide(p)}
        onNew={() => setDialog({ kind: "policy", mode: "new", from: viewing })} onExamples={() => examples.mutate()}
      />
      {undo && (
        <p className="pe-undo" role="status"><Icon name="Done" />{undo.text}{" "}
          <button type="button" className="link-button" onClick={() => { const u = undo; setUndo(null); void u.run(); }}><Icon name="Undo" />Undo</button>
          <button type="button" className="link-button" aria-label="Dismiss" title="Dismiss" onClick={() => setUndo(null)}><Icon name="Reject" /></button>
        </p>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}

      <section className="pe-engine" aria-label={`Rules engine: ${viewing.name}`}>
        <div className="pe-engine-head">
          <div>
            <h2>Rules engine: {viewing.name}</h2>
            <p className="pd-quiet">Every change is evaluated at once for the researched meetings.</p>
          </div>
          <div className="pd-dockrow">
            {more}
            {own && canWrite && <button type="button" className="secondary" disabled={backtest.isPending || dirty} aria-busy={backtest.isPending} onClick={() => backtest.mutate()}>Backtest</button>}
            {own && canWrite && <button type="button" className="secondary" disabled={dirty || waiting || problem !== "" || release.isPending} onClick={() => setDialog({ kind: "release" })}>{waiting ? "Waiting for release" : "Send for release"}</button>}
            {canWrite && <button type="button" className="secondary" onClick={() => setCriterion({ offerRule: true, done: (_key, _type, use) => { if (use) setDialog({ kind: "new-rule" }); else setTab("criteria"); } })}><Icon name="Add" />New criterion</button>}
            {canWrite && <button type="button" disabled={!current} onClick={() => setDialog({ kind: "new-rule" })}><Icon name="Add" />New rule</button>}
          </div>
        </div>
        {own && problem && !waiting && <p className="pd-note pd-need" role="status">This policy cannot be sent for release yet. {problem}</p>}
        {check.isError && own && <p className="error-text" role="alert">The rule tests could not run: {errorDetail(check.error)}</p>}
        {backtest.error && <p className="error-text" role="alert">{errorDetail(backtest.error)}</p>}
        {waiting && <p className="pd-note">{me?.approves_own ? "Release it" : "A second person releases it"} in the <a href="#/stewardship/review">Review Queue</a>. Until then the house policy stays in force.</p>}
        {dirty && <ChangeBar rules={changed.length} effect={effect.data} failed={effect.error} saving={save.isPending} saveError={save.error} onDiscard={() => setDrafts(({ [viewing.version]: _gone, ...rest }) => rest)} onSave={() => save.mutateAsync().catch(() => undefined)} />}

        {base.isError && <p className="error-text" role="alert">The rules could not be loaded: {errorDetail(base.error)}</p>}
        {base.isPending && <p className="pd-state loading">Loading the rules…</p>}
        {noRules ? (
          <div className="pe-empty">
            <p className="pd-say">The house policy has no rules yet</p>
            <p className="pd-lead">Until it has, the built-in limits of the guideline decide director elections and auditor ratifications, and an analyst decides the rest. Start from the draft rules, change them as you like and save them as a version.</p>
            {canWrite && <button type="button" disabled={starter.isPending} aria-busy={starter.isPending} onClick={() => starter.mutate()}>Start from the draft rules</button>}
            {starter.error && <p className="error-text" role="alert">{errorDetail(starter.error)}</p>}
          </div>
        ) : current && (
          <>
            <div className="pe-tabs">
              <Choice label="Show" value={tab} options={[["rules", `Rules ${rulesOf(current).length}`], ["criteria", `Criteria ${rows.length}`]]} onChange={setTab} />
              {tab === "rules" && <input type="search" aria-label="Search rules" placeholder="Search rules" value={query} onChange={(e) => setQuery(e.target.value)} />}
            </div>
            {tab === "criteria"
              ? <Criteria rows={rows} meetings={meetings} canWrite={canWrite} onNew={() => setCriterion({ offerRule: false, done: () => setTab("criteria") })} />
              : (
                <div className="pe-list scroll-box" tabIndex={0} role="region" aria-label="Rules">
                  <RuleList content={current} ctx={ctx} query={query} canWrite={canWrite} onChange={setDraft} onEdit={editRule} onCopy={copyRule} onDelete={deleteRule} />
                </div>
              )}
          </>
        )}
      </section>

      {dialog?.kind === "policy" && (
        <PolicyDialog policies={policies} mode={dialog.mode} from={dialog.from} onClose={() => setDialog(null)} onDone={(n) => { setDialog(null); setViewedPolicy(n); void refresh(); }} />
      )}
      {dialog?.kind === "new-rule" && current && (
        <NewRule ctx={ctx} taken={takenIds} meetings={meetings} onClose={() => setDialog(null)} onPick={(rule, position) => setDialog({ kind: "rule", rule, isNew: true, positions: [...current.positions, position] })} />
      )}
      {dialog?.kind === "rule" && current && (
        <RuleEditor
          key={dialog.rule.rule_id} rule={dialog.rule} isNew={dialog.isNew} positions={dialog.positions} criteria={rows} meetings={meetings} taken={takenIds}
          onApply={applyRule} onClose={() => setDialog(null)}
          onNewCriterion={(done) => setCriterion({ offerRule: false, done: (k, t) => done(k, t) })}
        />
      )}
      {criterion && (
        <CriterionDialog rows={rows} offerRule={criterion.offerRule} onClose={() => setCriterion(null)} onDone={(key, type, use) => { setCriterion(null); void refresh().then(() => criterion.done(key, type, use)); }} />
      )}
      {dialog?.kind === "release" && (
        <Modal title="Send for release?" onClose={() => setDialog(null)} compact noClose>
          <p className="pd-ask">“{viewing.name}” goes out together with its backtest{viewing.numbers ? ` on ${nItems(viewing.numbers.decided + viewing.numbers.refer)}` : ""}. {me?.approves_own ? "You release it in the Review Queue." : "A second person has to release it."} Until then the house policy stays in force.</p>
          <div className="pd-dockrow">
            <button type="button" disabled={release.isPending} aria-busy={release.isPending} onClick={() => release.mutate()}>Send for release</button>
            <button type="button" className="secondary" onClick={() => setDialog(null)}>Cancel</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
