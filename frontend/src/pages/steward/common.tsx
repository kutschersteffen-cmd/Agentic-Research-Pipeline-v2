import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { useMe } from "../../lib/reviewer";
import { dateText } from "../../lib/runs";
import type { StewardPolicyId, StewardPolicyInfo } from "../../types";
import { Icon } from "../../components/Icon";
import { apiMessage } from "../../lib/apiError";
import { GAP } from "../../lib/gap";

export const words = (s: string) => s.replace(/_/g, " ");

/** The signed-in user's name, or "" when signed out. The server records who decided. */
export const useActor = (): string => useMe()?.name ?? "";

export function usePolicy(policyId: StewardPolicyId) {
  const [info, setInfo] = useState<StewardPolicyInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    try {
      setInfo(await api.getStewardPolicy(policyId));
    } catch (err) {
      setError(apiMessage(err));
    }
  }, [policyId]);
  useEffect(() => {
    reload();
  }, [reload]);
  return { info, error, reload };
}

/** Save the working copy as a new version; activate any version with a named approver. */
export function VersionsPanel({
  policyId,
  info,
  workingCopy,
  dirty,
  invalid,
  actor,
  onSaved,
  onLoad,
  onActivated,
}: {
  policyId: StewardPolicyId;
  info: StewardPolicyInfo;
  workingCopy: unknown;
  dirty: boolean;
  /** Why the working copy cannot be saved (e.g. weights that do not add up), if it cannot. */
  invalid?: string;
  actor: string;
  onSaved: () => void;
  onLoad: (version: number) => void;
  onActivated: () => void;
}) {
  const me = useMe();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const ownVersion = (by: string) => !me?.approves_own && by.toLowerCase() === actor.toLowerCase();
  const needName = actor ? undefined : "Sign in above first";

  async function save() {
    setBusy("save");
    setError(null);
    setMessage(null);
    try {
      const res = await api.saveStewardPolicyVersion(policyId, { content: workingCopy, note });
      setNote("");
      setMessage(`Saved as version ${res.version}. It is not active until someone activates it.`);
      onSaved();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(null);
    }
  }
  async function activate(version: number) {
    setBusy(`activate-${version}`);
    setError(null);
    setMessage(null);
    try {
      await api.activateStewardPolicy(policyId, { version });
      setMessage(`Version ${version} is now active.`);
      onActivated();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(null);
    }
  }
  const lastActivation = (v: number) => [...info.activations].reverse().find((a) => a.version === v);

  return (
    <>
      <p className="help-text">
        Saving checks that the configuration runs and stores it as a new, unchangeable version. It only takes effect once {me?.approves_own ? "you activate it" : "a second person (not its author) activates it"}; every activation is logged, so you can always roll back.
      </p>
      <div className="inline-fields decision-controls">
        <input aria-label="Version note" placeholder="What changed and why" value={note} onChange={(e) => setNote(e.target.value)} />
        <button onClick={save} disabled={!actor || !dirty || !!invalid || busy !== null} aria-busy={busy !== null} title={needName ?? invalid ?? (dirty ? undefined : "No changes to save")}><Icon name="Save" />
          Save as new version
        </button>
      </div>
      {message && <p className="status-text">{message}</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Version</th>
              <th>Note</th>
              <th>Created</th>
              <th>Status</th>
              <th>
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {[...info.versions].reverse().map((v) => {
              const active = v.version === info.active_version;
              const act = lastActivation(v.version);
              return (
                <tr key={v.version} className={active ? "selected-row" : undefined}>
                  <td>v{v.version}</td>
                  <td>{v.note || "—"}</td>
                  <td>
                    {v.created_by}
                    {v.created_at ? `${GAP}${dateText(v.created_at)}` : ""}
                  </td>
                  <td>
                    {active ? <strong>active</strong> : "inactive"}
                    {act ? <span className="muted">{GAP}approved by {act.approved_by}</span> : null}
                  </td>
                  <td>
                    <div className="row-actions">
                      <button className="link-button" onClick={() => onLoad(v.version)}>
                        Load into editor
                      </button>
                      {!active && (
                        <button
                          onClick={() => activate(v.version)}
                          disabled={!actor || busy !== null || ownVersion(v.created_by)} aria-busy={busy !== null}
                          title={needName ?? (ownVersion(v.created_by) ? "Four-eyes: someone other than the author must activate" : undefined)}
                        ><Icon name="Start" />
                          Activate
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
