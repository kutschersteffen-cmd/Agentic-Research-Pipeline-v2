import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import { Modal } from "../../components/Modal";
import { errorDetail } from "../../lib/themeLayers";
import type { Analytics } from "../../lib/portfolioAnalytics";
import type { ScreenRule } from "../../lib/screenRules";

export type Destination = "argus" | "transitionPlan";
type Send = (to: Destination, path: string, count: number) => Promise<void> | void;
type Match = "any" | "all";

const NEW_PROGRAMME = "__new__";
const UNRESOLVED = "(unresolved)";

/** Ratified screen rules as toggle chips, the Any/All switch and a link to the Rules page (spec design-studio-redesign, slice 6). */
export function RuleFilter({ rules, pressed, onToggle, match, onMatch }: {
  rules: ScreenRule[]; pressed: string[]; onToggle: (id: string) => void; match: Match; onMatch: (m: Match) => void;
}) {
  return (
    <div className="rule-filter" role="group" aria-label="Filter by rules">
      <span className="field-label">Filter by rules</span>
      {rules.length === 0 && <span className="muted">No ratified screen rule yet.</span>}
      {rules.map((r) => (
        <button key={r.rule_id} type="button" className="analytics-chip" aria-pressed={pressed.includes(r.rule_id)} onClick={() => onToggle(r.rule_id)}>{r.name}</button>
      ))}
      {rules.length > 0 && (
        <span className="rule-switch" role="group" aria-label="Match">
          {(["any", "all"] as const).map((m) => (
            <button key={m} type="button" className="analytics-chip" aria-pressed={match === m} onClick={() => onMatch(m)}>{m === "any" ? "Any rule" : "All rules"}</button>
          ))}
        </span>
      )}
      <a href="#/transition/rules">Rules</a>
    </div>
  );
}

/** A dialog with one `Name` field and a submit button; a refusal stays in the dialog. */
export function NameDialog({ title, initial = "", submit, onClose, onSave }: {
  title: string; initial?: string; submit: string; onClose: () => void; onSave: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal title={title} onClose={onClose} compact>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await onSave(name.trim());
            onClose();
          } catch (err) {
            setError(errorDetail(err));
          }
        }}
      >
        <label className="field-label">Name<input value={name} onChange={(e) => setName(e.target.value)} autoFocus /></label>
        {error && <p className="error-text" role="alert">{error}</p>}
        <button type="submit" disabled={!name.trim()}>{submit}</button>
      </form>
    </Modal>
  );
}

function ProgrammeDialog({ onClose, onSend }: { onClose: () => void; onSend: (target: { programme_id?: string; programme_name?: string }) => Promise<void> }) {
  const programmes = useQuery({ queryKey: ["stewardship-programmes"], queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/programmes")).programmes });
  const [choice, setChoice] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const selected = choice ?? programmes.data?.[0]?.programme_id ?? NEW_PROGRAMME;
  const isNew = selected === NEW_PROGRAMME;
  return (
    <Modal title="Send to a StewardIQ programme" onClose={onClose} compact>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await onSend(isNew ? { programme_name: name.trim() } : { programme_id: selected });
            onClose();
          } catch (err) {
            setError(errorDetail(err));
          }
        }}
      >
        <label className="field-label">
          Programme
          <select value={selected} onChange={(e) => setChoice(e.target.value)}>
            {programmes.data?.map((p) => <option key={p.programme_id} value={p.programme_id}>{p.name}</option>)}
            <option value={NEW_PROGRAMME}>New programme…</option>
          </select>
        </label>
        {isNew && <label className="field-label">Name<input value={name} onChange={(e) => setName(e.target.value)} autoFocus /></label>}
        {programmes.isError && <p className="error-text" role="alert">The programmes could not be loaded: {errorDetail(programmes.error)}</p>}
        {error && <p className="error-text" role="alert">{error}</p>}
        <button type="submit" disabled={isNew && !name.trim()}>Send</button>
      </form>
    </Modal>
  );
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The bar under a company table: how many companies, then save them as a universe or send them on. `scopeKey` changes
 * with the chips, the switch, the pane and the grouping; the last result line goes away with it. */
export function SendBar({ rows, filtering, scopeKey, defaultName, onSendUniverse }: {
  rows: Analytics["rows"]; filtering: boolean; scopeKey: string; defaultName: string; onSendUniverse?: Send;
}) {
  const [dialog, setDialog] = useState<"universe" | "programme" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setNotice(null); setError(null); }, [scopeKey]);
  const ids = rows.filter((r) => r.key !== UNRESOLVED).map((r) => r.key);
  const count = plural(ids.length, "company", "companies");

  const save = async (name: string) => unwrap(await typedApi.POST("/api/design-studio/universe", { body: { company_ids: ids, name } }));
  async function saveAsUniverse(name: string) {
    const saved = await save(name);
    setNotice(`Saved ${saved.company_count} companies as a universe.${saved.skipped.length ? ` ${saved.skipped.length} without a universe id.` : ""}`);
  }
  async function sendOn(to: Destination) {
    setBusy(true);
    setError(null);
    try {
      const saved = await save(defaultName);
      await onSendUniverse?.(to, saved.path, saved.company_count);
    } catch (err) {
      setError(errorDetail(err));
    }
    setBusy(false);
  }
  async function propose(target: { programme_id?: string; programme_name?: string }) {
    const sent = unwrap(await typedApi.POST("/api/design-studio/handoff", { body: { company_ids: ids, ...target } }));
    setNotice(`Sent ${sent.added.length} to ${sent.programme_name} as proposed members.${sent.already.length ? ` ${sent.already.length} already there.` : ""}${sent.skipped.length ? ` ${sent.skipped.length} not in the house universe.` : ""}`);
  }

  const off = ids.length === 0 || busy;
  return (
    <div className="analytics-bar">
      <p className="analytics-count" role="status">{ids.length === 1 && filtering ? `${count} matches` : `${count} ${filtering ? "match" : "in scope"}`}</p>
      <button type="button" className="secondary" disabled={off} onClick={() => setDialog("universe")}>Save as universe</button>
      <span className="muted">Send to</span>
      <button type="button" disabled={off} onClick={() => setDialog("programme")}>StewardIQ programme</button>
      <button type="button" className="secondary" disabled={off} onClick={() => sendOn("argus")}>Extract data</button>
      <button type="button" className="secondary" disabled={off} onClick={() => sendOn("transitionPlan")}>Assess transition plans</button>
      {notice && <p className="muted analytics-notice" role="status">{notice}</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {dialog === "universe" && <NameDialog title="Save as universe" initial={defaultName} submit="Save" onClose={() => setDialog(null)} onSave={saveAsUniverse} />}
      {dialog === "programme" && <ProgrammeDialog onClose={() => setDialog(null)} onSend={propose} />}
    </div>
  );
}
