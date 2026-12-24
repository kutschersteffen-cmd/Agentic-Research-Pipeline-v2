import { useCallback, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { needsOther } from "../../../lib/reviewKeys";
import { useMe } from "../../../lib/reviewer";
import { DISCARD, useConfirm } from "../../../lib/useConfirm";
import { actionText, CHECKED, checkedByRules, NUMERIC, usedParameters, withParameters, type PolicyView } from "./guidelines";
import { Mandates } from "./Mandates";
import { BacktestView } from "./Backtest";
import { RulesView } from "./Rules";
import { WhatIfBody } from "./WhatIf";
import { errorDetail, voteKeys, votesApi, type Guidelines, type PolicyState, type Position } from "./votes";
import { LoadError } from "../../../components/LoadError";

/** Whether a rule reads the parameter, or one inside it (`markets_with_higher_threshold.EU`). */
const isUsed = (used: Set<string>, issue: string, name: string) => [...used].some((u) => u === `${issue}.${name}` || u.startsWith(`${issue}.${name}.`));


function ViewToggle({ view, onPick }: { view: PolicyView; onPick: (v: PolicyView) => void }) {
  const views: [PolicyView, string][] = [["guidelines", "Guidelines & backtest"], ["rules", "Rules"], ["seasons", "Backtest"], ["whatif", "What-If Simulator"]];
  return (
    <div className="st-seg" role="group" aria-label="Policy view">
      {views.map(([v, label]) => <button key={v} type="button" aria-pressed={view === v} onClick={() => onPick(v)}>{label}</button>)}
    </div>
  );
}

/** `#/proxybeacon/policy?view=…`: the house voting guidelines as a table, the rules of `rulesVersion`, a backtest by season and the What-If Simulator. */
export function Policy({ meetingParam, initialView, rulesVersion }: { meetingParam: string | null; initialView: PolicyView; rulesVersion: number | null }) {
  const me = useMe();
  const qc = useQueryClient();
  const [view, setView] = useState<PolicyView>(initialView);
  const [rulesSelection, setRulesSelection] = useState<PanelSelection | null>(null);
  const [rulesDirty, setRulesDirty] = useState(false);
  const { ask, dialog } = useConfirm();
  const setSubView = (next: PolicyView) => {
    const go = () => { setRulesDirty(false); setView(next); };
    if (view === "rules" && rulesDirty) ask(DISCARD, go);
    else go();
  };
  const policy = useQuery({ queryKey: voteKeys.policy, queryFn: votesApi.policy });
  const catalogue = useQuery({ queryKey: [...voteKeys.policy, "catalogue"], queryFn: votesApi.catalogue });
  const [changes, setChanges] = useState<Record<string, Record<string, unknown>>>({});
  const [picked, setPicked] = useState<string | null>(null);
  const pick = useRowPick();
  const p = policy.data;
  const canWrite = me != null && me.role !== "viewer";
  const preview = useMutation({ mutationFn: (content: Guidelines) => votesApi.preview(content) });
  const save = useMutation({
    mutationFn: (content: Guidelines) => votesApi.saveVersion(content),
    onSuccess: () => { setChanges({}); void qc.invalidateQueries({ queryKey: voteKeys.policy }); },
  });
  const activate = useMutation({ mutationFn: (v: number) => votesApi.activate(v), onSuccess: () => void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  const titles = useMemo(() => new Map((catalogue.data?.issues ?? []).map((i) => [i.issue_id, i])), [catalogue.data]);
  const draft = useMemo(() => (p ? withParameters(p.active, changes) : null), [p, changes]);
  const position = draft?.positions.find((x) => x.issue_id === picked) ?? null;
  const base = p?.active.positions.find((b) => b.issue_id === picked);
  const previewData = preview.data;
  const mayActivateFor = useCallback((createdBy: string) => me?.role === "approver" && !needsOther(me, [createdBy]), [me]);
  const { mutate: activateVersion } = activate; // stable, unlike `activate`, so the panel selection below is not rebuilt every render
  const onActivate = useCallback((version: number) => activateVersion(version), [activateVersion]);
  const activating = activate.isPending;
  const activateError = activate.error;
  const selection = useMemo<PanelSelection | null>(() => {
    if (!p || view === "whatif" || view === "rules" || view === "seasons") return null;
    const onChange = (name: string, value: unknown) => position && setChanges((c) => ({ ...c, [position.issue_id]: { ...c[position.issue_id], [name]: value } }));
    const title = position ? (titles.get(position.issue_id)?.title ?? position.issue_id) : "House voting guidelines";
    const content = (
      <PolicyPane
        policy={p} position={position} base={base ?? null} title={title} canEdit={canWrite} onChange={onChange} preview={previewData ?? null}
        mayActivateFor={mayActivateFor} onActivate={onActivate} activating={activating} activateError={activateError}
      />
    );
    return { title, detail: position ? position.issue_id : `Version ${p.active_version}`, panes: [{ id: "position", label: "Position", content }], tabs: {} };
  }, [p, view, position, base, titles, canWrite, previewData, activateError, activating, mayActivateFor, onActivate]);
  useContextSelection(view === "rules" ? rulesSelection : selection);
  if (view === "whatif") {
    return (
      <div className="pb-policy">
        <ViewToggle view="whatif" onPick={setSubView} />
        <WhatIfBody />
      </div>
    );
  }
  if (view === "seasons" && p) {
    return (
      <div className="pb-policy">
        <ViewToggle view="seasons" onPick={setSubView} />
        <BacktestView policy={p} canWrite={canWrite} />
      </div>
    );
  }
  if (view === "rules" && p) {
    return (
      <div className="pb-policy">
        <ViewToggle view="rules" onPick={setSubView} />
        {dialog}
        <RulesView
          policy={p} initialVersion={rulesVersion} canWrite={canWrite} categories={catalogue.data?.categories ?? []} categoryOf={(id) => titles.get(id)?.category}
          onSelection={setRulesSelection} onDirty={setRulesDirty} dirty={rulesDirty}
        />
      </div>
    );
  }
  if (!p || !draft) return policy.isError ? <LoadError what="The guidelines" error={policy.error} /> : <p className="muted loading">Loading the guidelines…</p>;

  const rules = p.active.rules;
  const used = rules ? usedParameters(rules) : null;
  const checkedIds = rules ? checkedByRules(rules) : CHECKED;
  const last = p.activations.at(-1);
  const subline = `Version ${p.active_version} · active · ${p.active_version === 0 || !last ? "bundled draft" : `activated by ${last.approved_by}`}. ${p.active.positions.length} positions, ${p.active.positions.filter((x) => checkedIds.has(x.issue_id)).length} ${rules ? "have a rule" : "checked automatically"}.${p.active_version === 0 ? " Illustrative draft, not an approved house policy." : ""}`;
  const groups = (catalogue.data?.categories ?? []).map((c) => [c, draft.positions.filter((x) => titles.get(x.issue_id)?.category === c)] as const).filter(([, list]) => list.length > 0);
  const rowsFor = groups.length > 0 ? groups : ([["Positions", draft.positions]] as const);

  return (
    <div className="pb-policy">
      <ViewToggle view="guidelines" onPick={setSubView} />
      <p>{subline}</p>
      <div className="pb-bar2">
        <button type="button" className="secondary" disabled={!canWrite || preview.isPending} aria-busy={preview.isPending} onClick={() => preview.mutate(draft)}>Preview</button>
        <button type="button" disabled={!canWrite || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate(draft)}>Save as version</button>
        {(preview.error ?? save.error) && <span className="error-text" role="alert">{errorDetail(preview.error ?? save.error)}</span>}
      </div>
      <Mandates positions={p.active.positions} titles={new Map([...titles].map(([id, t]) => [id, t.title]))} meetingParam={meetingParam} />
      <h2>House voting guidelines</h2>
      <div className="scroll-box">
        <table className="pb-positions" aria-label="House voting guidelines">
          <thead><tr><th>Position</th><th>Category</th><th>Action</th><th>Target</th><th>Parameters</th><th /></tr></thead>
          <tbody>
            {rowsFor.flatMap(([category, list]) => list.map((x) => (
              <tr key={x.issue_id} data-row aria-selected={picked === x.issue_id} onClick={() => pick(picked === x.issue_id, () => setPicked(x.issue_id), () => setPicked(null))}>
                <td><button type="button" className="pb-item" aria-expanded={picked === x.issue_id}>{titles.get(x.issue_id)?.title ?? x.issue_id}</button> <span className="muted pb-key">{x.issue_id}</span></td>
                <td className="muted">{category}</td>
                <td>{actionText(x.action)}</td>
                <td className="muted">{x.vote_target?.replaceAll("_", " ")}</td>
                <td className="muted pb-key">{Object.entries(x.parameters).map(([k, v]) => `${k} ${v === null ? "not set" : typeof v === "object" ? JSON.stringify(v) : String(v)}${used && !isUsed(used, x.issue_id, k) ? " (Not used by a rule)" : ""}`).join(" · ")}</td>
                <td>{checkedIds.has(x.issue_id) && <span className="pb-checked">Checked</span>}</td>
              </tr>
            )))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** One position in the panel: action, target, rationale and, for people who may write, its parameters as a form. */
type PolicyPaneProps = {
  policy: PolicyState;
  position: Position | null; base: Position | null; title: string; canEdit: boolean; onChange: (name: string, value: unknown) => void;
  preview: Awaited<ReturnType<typeof votesApi.preview>> | null;
  mayActivateFor: (createdBy: string) => boolean; onActivate: (version: number) => void; activating: boolean; activateError: unknown;
};

/** The panel's Position tab: the picked guideline, the live check, what a preview changes and the versions with Activate. */
function PolicyPane({ policy, position, base, title, canEdit, onChange, preview, mayActivateFor, onActivate, activating, activateError }: PolicyPaneProps) {
  return (
    <>
      {position && base ? (
        <section aria-label="Guideline">
          <h3>{title}</h3>
          <PositionDetail position={position} base={base} canEdit={canEdit} onChange={onChange} />
        </section>
      ) : <p className="muted">Pick a position to see its guideline.</p>}
      {!policy.active.rules && <LiveCheck key={position?.issue_id ?? "none"} initial={position && NUMERIC.some(([id]) => id === position.issue_id) ? position.issue_id : null} />}
      <section aria-label="What changes">
        <h3>What changes</h3>
        {!preview ? <p className="muted">Edit a position and choose Preview.</p> : preview.changed.length === 0 ? <p>No recommendation changes.</p> : (
          <ul className="pb-changes">
            {preview.changed.map((c) => <li key={c.item_id}>{c.company_name}, item {c.item_number}: {c.from} → {c.to}, {c.issue_ids.join(", ")}</li>)}
          </ul>
        )}
        {preview && <p className="muted">{preview.unchanged} unchanged</p>}
      </section>
      <section aria-label="Versions">
        <h3>Versions</h3>
        <ul className="pb-versions">
          {[...policy.versions].reverse().map((v) => {
            const isActive = v.version === policy.active_version;
            return (
              <li key={v.version}>
                <span>Version {v.version} · {v.version === 0 ? "bundled draft" : `saved by ${v.created_by}`} · {isActive ? "active" : "not active"}</span>
                {!isActive && (
                  <>
                    <button type="button" className="secondary" disabled={!mayActivateFor(v.created_by) || activating} aria-busy={activating} onClick={() => onActivate(v.version)}>Activate</button>
                    {!mayActivateFor(v.created_by) && <span className="muted">Needs an approver other than {v.created_by}</span>}
                  </>
                )}
              </li>
            );
          })}
        </ul>
        {activateError != null && <p className="error-text" role="alert">{errorDetail(activateError)}</p>}
      </section>
    </>
  );
}

function PositionDetail({ position, base, canEdit, onChange }: { position: Position; base: Position; canEdit: boolean; onChange: (name: string, value: unknown) => void }) {
  const params = Object.entries(position.parameters);
  return (
    <div className="pb-position">
      <p>{actionText(position.action)} · <span className="muted">{position.vote_target}</span>{CHECKED.has(position.issue_id) && <> · <span className="pb-checked">Checked</span></>}</p>
      <p className="muted">{position.rationale}</p>
      {canEdit && params.length > 0 && (
        <div className="pb-paramform">
          {params.map(([name, value]) => <ParamField key={name} name={name} value={value} base={base.parameters[name]} onChange={(v) => onChange(name, v)} />)}
        </div>
      )}
    </div>
  );
}

/** A field follows the JSON type the active version has: number or null, boolean, or read-only text. */
function ParamField({ name, value, base, onChange }: { name: string; value: unknown; base: unknown; onChange: (v: unknown) => void }) {
  if (typeof base === "number" || base === null)
    return <label>{name}<input type="number" value={value === null ? "" : String(value)} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} /></label>;
  if (typeof base === "boolean")
    return <label className="pb-check-field"><input type="checkbox" checked={value === true} onChange={(e) => onChange(e.target.checked)} />{name}</label>;
  return <label>{name}<input type="text" readOnly value={typeof value === "string" ? value : JSON.stringify(value)} /></label>;
}

/** The live check of one threshold: pick a position, type a value. */
function LiveCheck({ initial }: { initial: string | null }) {
  const [issue, setIssue] = useState(initial ?? NUMERIC[0][0]);
  const [value, setValue] = useState("");
  const check = useQuery({
    queryKey: ["stewardiq", "vote", "rule-check", issue, value],
    queryFn: () => votesApi.ruleCheck(issue, Number(value)),
    enabled: value.trim() !== "" && !Number.isNaN(Number(value)),
    retry: false,
  });
  const c = check.data;
  const line = !c ? null : c.limit === null ? `${c.parameter} not set → Skipped` : `${c.parameter} ${c.limit} → ${c.fires ? "Fires: against" : "Passes"}`;
  return (
    <section aria-label="Live guideline check" className="pb-live">
      <h3>Live guideline check</h3>
      <div className="pb-bar2">
        <div className="pb-field">
          <label htmlFor="pb-live-issue">Position</label>
          <select id="pb-live-issue" value={issue} onChange={(e) => setIssue(e.target.value)}>{NUMERIC.map(([id]) => <option key={id} value={id}>{id}</option>)}</select>
        </div>
        <div className="pb-field">
          <label htmlFor="pb-live-value">Value</label>
          <input id="pb-live-value" type="number" value={value} onChange={(e) => setValue(e.target.value)} />
        </div>
      </div>
      {line && <p>{line}</p>}
      {check.isError && <p className="error-text" role="alert">{errorDetail(check.error)}</p>}
    </section>
  );
}
