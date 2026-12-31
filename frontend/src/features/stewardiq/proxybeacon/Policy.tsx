import { useCallback, useMemo, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { needsOther } from "../../../lib/reviewKeys";
import { useMe } from "../../../lib/reviewer";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { CHECKED, checkedByRules, NUMERIC, parameterLabel, parameterText, sentence, usedParameters, voteText, withParameters, type ParameterWords, type PolicyView } from "./guidelines";
import { Icon } from "../../../components/Icon";
import { Mandates } from "./Mandates";
import { BacktestView } from "./Backtest";
import { RulesView } from "./Rules";
import { errorDetail, voteKeys, votesApi, type Guidelines, type PolicyState, type Position } from "./votes";
import { LoadError } from "../../../components/LoadError";
import { GAP } from "../../../lib/gap";

/** Whether a rule reads the parameter, or one inside it (`markets_with_higher_threshold.EU`). */
const isUsed = (used: Set<string>, issue: string, name: string) => [...used].some((u) => u === `${issue}.${name}` || u.startsWith(`${issue}.${name}.`));


/** `#/proxybeacon/policy?tab=…`: the house voting guidelines as a table (`positions`), the client mandates, the season test and the rule tests of `rulesVersion`. */
export function Policy({ meetingParam, initialView, rulesVersion }: { meetingParam: string | null; initialView: PolicyView; rulesVersion: number | null }) {
  const me = useMe();
  const qc = useQueryClient();
  const view = initialView;
  const [rulesSelection, setRulesSelection] = useState<PanelSelection | null>(null);
  const [rulesDirty, setRulesDirty] = useState(false);
  const policy = useQuery({ queryKey: voteKeys.policy, queryFn: votesApi.policy });
  const catalogue = useQuery({ queryKey: [...voteKeys.policy, "catalogue"], queryFn: votesApi.catalogue });
  const [changes, setChanges] = useState<Record<string, Record<string, unknown>>>({});
  // A change of tab, or of page, asks first while a parameter or a rule is changed and not saved.
  const { question } = useLeaveQuestion(Object.keys(changes).length > 0 || rulesDirty, () => { setChanges({}); setRulesDirty(false); });
  const [picked, setPicked] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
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
  const used = useMemo(() => (p?.active.rules ? usedParameters(p.active.rules) : null), [p]);
  const mayActivateFor = useCallback((createdBy: string) => me?.role === "approver" && !needsOther(me, [createdBy]), [me]);
  const { mutate: activateVersion } = activate; // stable, unlike `activate`, so the panel selection below is not rebuilt every render
  const onActivate = useCallback((version: number) => activateVersion(version), [activateVersion]);
  const activating = activate.isPending;
  const activateError = activate.error;
  const { mutate: runPreview, isPending: previewing, error: previewError } = preview;
  const { mutate: saveVersion, isPending: saving, error: saveError } = save;
  const selection = useMemo<PanelSelection | null>(() => {
    if (!p || view !== "positions") return null;
    const onChange = (name: string, value: unknown) => position && setChanges((c) => ({ ...c, [position.issue_id]: { ...c[position.issue_id], [name]: value } }));
    const title = position ? (titles.get(position.issue_id)?.title ?? position.issue_id) : "House voting guidelines";
    const content = (
      <PolicyPane
        policy={p} position={position} base={base ?? null} title={title} canEdit={canWrite} onChange={onChange} preview={previewData ?? null}
        titleOf={(id) => titles.get(id)?.title ?? id} words={position ? titles.get(position.issue_id)?.parameters : undefined} unused={(name) => !!used && !!position && !isUsed(used, position.issue_id, name)}
        actions={draft && (
          <div className="pb-bar2">
            <button type="button" className="secondary" disabled={!canWrite || previewing} aria-busy={previewing} onClick={() => runPreview(draft)}>Preview</button>
            <button type="button" disabled={!canWrite || saving} aria-busy={saving} onClick={() => saveVersion(draft)}>Save as version</button>
            {(previewError ?? saveError) && <span className="error-text" role="alert">{errorDetail(previewError ?? saveError)}</span>}
          </div>
        )}
        mayActivateFor={mayActivateFor} onActivate={onActivate} activating={activating} activateError={activateError}
      />
    );
    return { title, detail: position ? position.issue_id : `Version ${p.active_version}`, panes: [{ id: "position", label: "Position", content }], tabs: {} };
  }, [p, view, position, base, titles, canWrite, previewData, activateError, activating, mayActivateFor, onActivate, used, draft, previewing, previewError, saving, saveError, runPreview, saveVersion]);
  useContextSelection(view === "tests" ? rulesSelection : selection);
  if (view === "seasons" && p) return <div className="pb-policy"><BacktestView policy={p} canWrite={canWrite} /></div>;
  if (view === "tests" && p) {
    return (
      <div className="pb-policy">
        {question}
        <RulesView
          policy={p} initialVersion={rulesVersion} canWrite={canWrite} categories={catalogue.data?.categories ?? []} categoryOf={(id) => titles.get(id)?.category}
          onSelection={setRulesSelection} onDirty={setRulesDirty} dirty={rulesDirty}
        />
      </div>
    );
  }
  if (!p || !draft) return policy.isError ? <LoadError what="The guidelines" error={policy.error} /> : <p className="muted loading">Loading the guidelines…</p>;

  const rules = p.active.rules;
  const checkedIds = rules ? checkedByRules(rules) : CHECKED;
  const categoryOf = (id: string) => titles.get(id)?.category ?? "";
  const nameOf = (id: string) => titles.get(id)?.title ?? id;
  const q = search.trim().toLowerCase();
  const rows = draft.positions.filter((x) => (category === "" || categoryOf(x.issue_id) === category) && (q === "" || nameOf(x.issue_id).toLowerCase().includes(q)));

  if (view === "mandates") return <div className="pb-policy"><Mandates positions={p.active.positions} titles={new Map([...titles].map(([id, t]) => [id, t.title]))} meetingParam={meetingParam} /></div>;

  return (
    <div className="pb-policy">
      {question}
      <div className="pb-filter">
        <input type="search" className="pb-find" placeholder="Search position" aria-label="Search position" value={search} onChange={(e) => setSearch(e.target.value)} />
        <div className="chips pb-cats" role="group" aria-label="Category">
          {["", ...(catalogue.data?.categories ?? [])].map((c) => <button key={c} type="button" aria-pressed={category === c} onClick={() => setCategory(c)}>{c === "" ? "All" : sentence(c)}</button>)}
        </div>
        <span className="muted pb-count" role="status">{rows.length} of {draft.positions.length}</span>
      </div>
      {rows.length === 0 ? <p className="muted">No position matches.</p> : (
        <div className="scroll-box">
          <table className="pb-positions phone-rows" aria-label="House voting guidelines">
            <thead><tr><th>Position</th><th>We vote</th><th>Checked</th></tr></thead>
            <tbody>
              {rows.map((x) => (
                <tr key={x.issue_id} data-row aria-selected={picked === x.issue_id} onClick={() => pick(picked === x.issue_id, () => setPicked(x.issue_id), () => setPicked(null))}>
                  <td data-name><button type="button" className="pb-item" aria-expanded={picked === x.issue_id}>{nameOf(x.issue_id)}</button><small className="pb-cat">{sentence(categoryOf(x.issue_id))}</small></td>
                  <td data-label="We vote">{voteText(x.action, x.vote_target)}</td>
                  <td data-label="Checked">{checkedIds.has(x.issue_id) ? <span className="pb-checked"><Icon name="Done" />By rule</span> : <span className="muted">By a person</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** One position in the panel: action, target, rationale and, for people who may write, its parameters as a form. */
type PolicyPaneProps = {
  policy: PolicyState;
  position: Position | null; base: Position | null; title: string; canEdit: boolean; onChange: (name: string, value: unknown) => void;
  preview: Awaited<ReturnType<typeof votesApi.preview>> | null;
  mayActivateFor: (createdBy: string) => boolean; onActivate: (version: number) => void; activating: boolean; activateError: unknown;
  words?: Record<string, ParameterWords>; unused: (parameter: string) => boolean; titleOf: (id: string) => string; actions: ReactNode;
};

/** The panel's Position tab: the picked guideline, the live check, what a preview changes and the versions with Activate. */
function PolicyPane({ policy, position, base, title, canEdit, onChange, preview, mayActivateFor, onActivate, activating, activateError, words, unused, titleOf, actions }: PolicyPaneProps) {
  return (
    <>
      {position && base ? (
        <section aria-label="Guideline">
          <h3>{title}</h3>
          <PositionDetail position={position} base={base} canEdit={canEdit} onChange={onChange} words={words} unused={unused} />
          {actions}
        </section>
      ) : <p className="muted">Pick a position to see its guideline.</p>}
      {!policy.active.rules && <LiveCheck key={position?.issue_id ?? "none"} titleOf={titleOf} initial={position && NUMERIC.some(([id]) => id === position.issue_id) ? position.issue_id : null} />}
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
                <span>Version {v.version}{GAP}{v.version === 0 ? "bundled draft" : `saved by ${v.created_by}`}{GAP}{isActive ? "active" : "not active"}</span>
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

function PositionDetail({ position, base, canEdit, onChange, words, unused }: { position: Position; base: Position; canEdit: boolean; onChange: (name: string, value: unknown) => void; words?: Record<string, ParameterWords>; unused: (parameter: string) => boolean }) {
  const params = Object.entries(position.parameters);
  return (
    <div className="pb-position">
      <p>{voteText(position.action, position.vote_target)}{CHECKED.has(position.issue_id) && <>{GAP}<span className="pb-checked"><Icon name="Done" />By rule</span></>}</p>
      <p className="muted">{position.rationale}</p>
      {!canEdit && params.length > 0 && (
        <ul className="pb-limits">{params.map(([name, value]) => <li key={name}>{parameterText(name, value, words?.[name])}{unused(name) ? <span className="muted"> (Not used by a rule)</span> : null}</li>)}</ul>
      )}
      {canEdit && params.length > 0 && (
        <div className="pb-paramform">
          {params.map(([name, value]) => <ParamField key={name} label={parameterLabel(name, words?.[name])} text={parameterText(name, value, words?.[name]).split(": ").slice(1).join(": ")} value={value} base={base.parameters[name]} onChange={(v) => onChange(name, v)} note={unused(name) ? "Not used by a rule" : null} />)}
        </div>
      )}
    </div>
  );
}

/** A field follows the JSON type the active version has: number or null, boolean, or read-only text. */
function ParamField({ label, text, value, base, onChange, note }: { label: string; text: string; value: unknown; base: unknown; onChange: (v: unknown) => void; note: string | null }) {
  const hint = note && <small className="muted">{note}</small>;
  if (typeof base === "number" || base === null)
    return <label>{label}<input type="number" value={value === null ? "" : String(value)} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />{hint}</label>;
  if (typeof base === "boolean")
    return <label className="pb-check-field"><input type="checkbox" checked={value === true} onChange={(e) => onChange(e.target.checked)} />{label}{hint}</label>;
  return <label>{label}<input type="text" readOnly value={text} />{hint}</label>;
}

/** The live check of one threshold: pick a position, type a value. */
function LiveCheck({ initial, titleOf }: { initial: string | null; titleOf: (id: string) => string }) {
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
          <select id="pb-live-issue" value={issue} onChange={(e) => setIssue(e.target.value)}>{NUMERIC.map(([id]) => <option key={id} value={id}>{titleOf(id)}</option>)}</select>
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
