import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../../lib/reviewer";
import { actionText, CHECKED, NUMERIC, withParameters } from "./guidelines";
import { Mandates } from "./Mandates";
import { errorDetail, voteKeys, votesApi, type Guidelines, type Position } from "./votes";

/** `#/proxybeacon/policy`: the house voting guidelines, a live check of one threshold, a preview of a change and the versions. */
export function Policy({ meetingParam }: { meetingParam: string | null }) {
  const me = useMe();
  const qc = useQueryClient();
  const policy = useQuery({ queryKey: voteKeys.policy, queryFn: votesApi.policy });
  const catalogue = useQuery({ queryKey: [...voteKeys.policy, "catalogue"], queryFn: votesApi.catalogue });
  const [changes, setChanges] = useState<Record<string, Record<string, unknown>>>({});
  const [editing, setEditing] = useState<string | null>(null);
  const p = policy.data;
  const canWrite = me != null && me.role !== "viewer";
  const preview = useMutation({ mutationFn: (content: Guidelines) => votesApi.preview(content) });
  const save = useMutation({
    mutationFn: (content: Guidelines) => votesApi.saveVersion(content),
    onSuccess: () => { setChanges({}); void qc.invalidateQueries({ queryKey: voteKeys.policy }); },
  });
  const activate = useMutation({ mutationFn: (v: number) => votesApi.activate(v), onSuccess: () => void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  if (!p) return policy.isError ? <p className="error-text" role="alert">The guidelines could not be loaded: {errorDetail(policy.error)}</p> : <p className="muted">Loading the guidelines…</p>;

  const draft = withParameters(p.active, changes);
  const last = p.activations.at(-1);
  const subline = `Version ${p.active_version} · active · ${p.active_version === 0 || !last ? "bundled draft" : `activated by ${last.approved_by}`}. ${p.active.positions.length} positions, ${p.active.positions.filter((x) => CHECKED.has(x.issue_id)).length} checked automatically.${p.active_version === 0 ? " Illustrative draft, not an approved house policy." : ""}`;
  const titles = new Map((catalogue.data?.issues ?? []).map((i) => [i.issue_id, i]));
  const groups = (catalogue.data?.categories ?? []).map((c) => [c, draft.positions.filter((x) => titles.get(x.issue_id)?.category === c)] as const).filter(([, list]) => list.length > 0);

  return (
    <div className="pb-policy">
      <p>{subline}</p>
      <div className="pb-bar2">
        <button type="button" className="secondary" disabled={!canWrite || preview.isPending} onClick={() => preview.mutate(draft)}>Preview</button>
        <button type="button" disabled={!canWrite || save.isPending} onClick={() => save.mutate(draft)}>Save as version</button>
        {(preview.error ?? save.error ?? activate.error) && <span className="error-text" role="alert">{errorDetail(preview.error ?? save.error ?? activate.error)}</span>}
      </div>
      <LiveCheck />
      <Mandates positions={p.active.positions} titles={new Map([...titles].map(([id, t]) => [id, t.title]))} meetingParam={meetingParam} />
      <div className="pb-policy-cols">
        <section aria-label="House voting guidelines">
          <h2>House voting guidelines</h2>
          {groups.map(([category, list]) => (
            <div key={category}>
              <h3>{category}</h3>
              <ul className="pb-positions">
                {list.map((x) => (
                  <li key={x.issue_id}>
                    <PositionRow position={x} title={titles.get(x.issue_id)?.title ?? x.issue_id} base={p.active.positions.find((b) => b.issue_id === x.issue_id)!}
                      open={editing === x.issue_id} canEdit={canWrite} onToggle={() => setEditing(editing === x.issue_id ? null : x.issue_id)}
                      onChange={(name, value) => setChanges({ ...changes, [x.issue_id]: { ...changes[x.issue_id], [name]: value } })} />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
        <div className="pb-sidecol">
          <section aria-label="What changes">
            <h2>What changes</h2>
            {!preview.data ? <p className="muted">Edit a position and choose Preview.</p> : preview.data.changed.length === 0 ? <p>No recommendation changes.</p> : (
              <ul className="pb-changes">
                {preview.data.changed.map((c) => <li key={c.item_id}>{c.company_name}, item {c.item_number}: {c.from} → {c.to}, {c.issue_ids.join(", ")}</li>)}
              </ul>
            )}
            {preview.data && <p className="muted">{preview.data.unchanged} unchanged</p>}
          </section>
          <section aria-label="Versions">
            <h2>Versions</h2>
            <ul className="pb-versions">
              {[...p.versions].reverse().map((v) => {
                const isActive = v.version === p.active_version;
                const mayActivate = me?.role === "approver" && me.user_id !== v.created_by;
                return (
                  <li key={v.version}>
                    <span>Version {v.version} · {v.version === 0 ? "bundled draft" : `saved by ${v.created_by}`} · {isActive ? "active" : "not active"}</span>
                    {!isActive && (
                      <>
                        <button type="button" className="secondary" disabled={!mayActivate || activate.isPending} onClick={() => activate.mutate(v.version)}>Activate</button>
                        {!mayActivate && <span className="muted">Needs an approver other than {v.created_by}</span>}
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}

/** One position: title, action, target, parameters, rationale; Edit opens its parameters as a form. */
function PositionRow({ position, title, base, open, canEdit, onToggle, onChange }: {
  position: Position; title: string; base: Position; open: boolean; canEdit: boolean; onToggle: () => void; onChange: (name: string, value: unknown) => void;
}) {
  const params = Object.entries(position.parameters);
  return (
    <div className="pb-position">
      <div className="pb-posline">
        <strong>{title}</strong>
        <span className="muted pb-key">{position.issue_id}</span>
        <span>{actionText(position.action)}</span>
        <span className="muted">{position.vote_target}</span>
        {CHECKED.has(position.issue_id) && <span className="pb-checked">Checked</span>}
        {canEdit && params.length > 0 && <button type="button" className="secondary" aria-expanded={open} onClick={onToggle}>Edit</button>}
      </div>
      {params.length > 0 && <p className="muted pb-key">{params.map(([k, v]) => `${k} ${v === null ? "not set" : typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ")}</p>}
      <p className="muted">{position.rationale}</p>
      {open && (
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
function LiveCheck() {
  const [issue, setIssue] = useState(NUMERIC[0][0]);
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
      <h2>Live guideline check</h2>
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
