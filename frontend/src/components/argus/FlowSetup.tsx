import { useEffect, useState, type ReactNode } from "react";
import { api } from "../../api/client";
import { ChoiceOptions } from "../ArgusProfileFields";
import { NO_OVERRIDES, PARSERS, RERANKERS, SEARCHES, effectiveSettings, modePatch, nextOverrides, pickedProfile, sameOverrides } from "../../lib/argusProfiles";
import type { ArgusFlow as Flow, ArgusProfile, ArgusProfileOverrides, ArgusProfileSettings, StepSettings } from "../../types";

const PASSAGES = [1, 3, 5, 8, 10, 15, 20, 30, 50];
const CANDIDATES = [10, 20, 30, 50, 100, 200];
const COSTS = [1, 5, 10, 25, 50, 100, 250, 1000];

/** The numbers a select offers, with the one the run has now when it is not among them. */
const withCurrent = (list: number[], now: number | null | undefined) => (now == null || list.includes(now) ? list : [...list, now].sort((a, b) => a - b));

function Row({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return (
    <div className="flow-set-row">
      <label htmlFor={id}>{label}</label>
      {children}
    </div>
  );
}

/** The panel's `Setup` tab of an Argus flow (spec research-workbench, slice 5): every setting of the run as a select, in five groups, then
 * what will happen and `Start`. A change is saved on the flow at once. */
export function FlowSetup({ flow, busy, ready, act, summary, error, onStart }: {
  flow: Flow;
  busy: boolean;
  /** The flow has what the backend asks for first (a chosen profile); until then Start waits instead of answering 400. */
  ready: boolean;
  act: (fn: () => Promise<Flow | void>) => void;
  /** What will happen, one line each. */
  summary: string[];
  error: string;
  onStart: () => void;
}) {
  const id = flow.flow_id;
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  const [modes, setModes] = useState<Record<string, StepSettings> | null>(null);
  useEffect(() => {
    api.listArgusProfiles().then(setProfiles, () => undefined);
    api.getExtractionPipeline("custom").then((p) => setModes(p.modes), () => undefined);
  }, []);
  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const overrides: ArgusProfileOverrides = flow.settings.overrides ?? NO_OVERRIDES;
  const now = picked ? effectiveSettings(picked.settings, overrides) : null;
  const save = (name: string, o: ArgusProfileOverrides) => act(() => api.patchArgusFlow(id, { settings: { ...flow.settings, profile: name, overrides: o } }));
  const change = (patch: Partial<ArgusProfileSettings>) => {
    if (!picked) return;
    const next = nextOverrides(picked.settings, overrides, patch);
    if (flow.settings.profile !== picked.name || !sameOverrides(overrides, next)) save(picked.name, next);
  };
  const number = (v: string) => (v === "" ? null : Number(v));
  const app = (key: keyof ArgusProfileSettings) => !!picked && picked.settings[key] == null;

  return (
    <div className="flow-setup">
      {!picked || !now ? (
        <p className="muted" role="status">{profiles === null ? "Loading the settings…" : "No settings profile found."}</p>
      ) : (
        <>
          <div className="ag-paper ag-trial-preview" data-box="paper" aria-label="Live trial preview">
            <div className="ag-paper-meta">
              <span>Live Trial Preview</span>
              <span>{picked.name} · {now.mode}</span>
            </div>
            <span>
              Ready to run <mark>{now.parser ?? "default parser"}</mark> · {now.search ?? "hybrid"} search · cap{" "}
              <mark>${now.cost_limit_usd}</mark> across {flow.companies.length} {flow.companies.length === 1 ? "company" : "companies"}.
            </span>
          </div>
          <h3>Scope</h3>
          <Row id="fs-profile" label="Profile">
            <select id="fs-profile" value={picked.name} disabled={busy} onChange={(e) => save(e.target.value, NO_OVERRIDES)}>
              {profiles!.map((p) => <option key={p.name} value={p.name}>{p.default ? `${p.name} (default)` : p.name}</option>)}
            </select>
          </Row>
          <Row id="fs-mode" label="Mode">
            <select id="fs-mode" value={now.mode} disabled={busy} onChange={(e) => change(modePatch(e.target.value as typeof now.mode, modes))}>
              <option value="cheap">cheap</option>
              <option value="normal">normal</option>
              <option value="max">max</option>
            </select>
          </Row>
          <Row id="fs-cost" label="Cost limit (USD)">
            <select id="fs-cost" value={now.cost_limit_usd} disabled={busy} onChange={(e) => change({ cost_limit_usd: Number(e.target.value) })}>
              {withCurrent(COSTS, now.cost_limit_usd).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </Row>

          <h3>Documents</h3>
          <Row id="fs-parser" label="PDF reader">
            <select id="fs-parser" value={now.parser ?? ""} disabled={busy} onChange={(e) => change({ parser: (e.target.value || null) as typeof now.parser })}>
              <ChoiceOptions list={PARSERS} appSetting={app("parser")} />
            </select>
          </Row>

          <h3>Extraction</h3>
          <Row id="fs-search" label="Search">
            <select id="fs-search" value={now.search ?? ""} disabled={busy} onChange={(e) => change({ search: (e.target.value || null) as typeof now.search })}>
              <ChoiceOptions list={SEARCHES} appSetting={app("search")} />
            </select>
          </Row>
          <Row id="fs-passages" label="Passages per field">
            <select id="fs-passages" value={now.passages_per_field} disabled={busy} onChange={(e) => change({ passages_per_field: Number(e.target.value) })}>
              {withCurrent(PASSAGES, now.passages_per_field).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </Row>
          <Row id="fs-batch" label="Speed">
            <select id="fs-batch" value={flow.settings.batch ? "batch" : "live"} disabled={busy} onChange={(e) => act(() => api.patchArgusFlow(id, { settings: { ...flow.settings, batch: e.target.value === "batch" } }))}>
              <option value="live">Live</option>
              <option value="batch">Batch (50% cheaper, slower)</option>
            </select>
          </Row>

          <h3>Verification</h3>
          <Row id="fs-reranker" label="Reranker">
            <select id="fs-reranker" value={now.reranker ?? ""} disabled={busy} onChange={(e) => change({ reranker: (e.target.value || null) as typeof now.reranker })}>
              <ChoiceOptions list={RERANKERS} appSetting={app("reranker")} />
            </select>
          </Row>
          <Row id="fs-candidates" label="Passages the reranker sees">
            <select id="fs-candidates" value={now.rerank_candidates ?? ""} disabled={busy} onChange={(e) => change({ rerank_candidates: number(e.target.value) })}>
              <option value="">App setting</option>
              {withCurrent(CANDIDATES, now.rerank_candidates).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </Row>

          <h3>Output</h3>
          <Row id="fs-review" label="Review the whole run at the end">
            <select id="fs-review" value={now.run_review ? "yes" : "no"} disabled={busy} onChange={(e) => change({ run_review: e.target.value === "yes" })}>
              <option value="yes">Yes</option>
              <option value="no">No</option>
            </select>
          </Row>
          <p className="muted"><a href="#/argus/settings">Edit the profiles and the models in Settings</a></p>
        </>
      )}
      <h3>What will happen</h3>
      <ul className="flow-summary">
        {summary.map((line) => <li key={line}>{line}</li>)}
      </ul>
      {error && <p className="error-text" role="alert">{error}</p>}
      {!ready && <p className="muted">Choose what to extract first (the Profile step), then start.</p>}
      <button type="button" disabled={busy || !ready} onClick={onStart}>Start</button>
    </div>
  );
}
