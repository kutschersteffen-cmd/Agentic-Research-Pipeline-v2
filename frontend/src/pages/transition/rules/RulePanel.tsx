import { useMemo, useState } from "react";
import { screenRulesApi, type ScreenRule } from "../../../lib/screenRules";
import type { PanelSelection } from "../../../lib/contextPanel";
import type { Me } from "../../../lib/reviewKeys";
import type { AlertRule } from "../../../types";

export type Row = { id: string; name: string; condition: string; state: string } & (
  | { kind: "alert"; rule: AlertRule }
  | { kind: "screen"; rule: ScreenRule }
);

/** What the context panel shows for the open rule (spec design-studio-linear, slice 3): the name in the head with `Ratify` and
 * `Delete` under it, the condition, kind and four-eyes state in the `Checks` tab. `null` while no rule is open. */
export function useRuleSelection(row: Row | null, me: Me | null, canWrite: boolean, onClose: () => void, onChanged: () => void): PanelSelection | null {
  const [failed, setFailed] = useState<{ id: string; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const id = row?.id, rule = row?.rule, name = row?.name, condition = row?.condition, kind = row?.kind;
  const error = failed && failed.id === id ? failed.message : null;
  return useMemo(() => {
    if (id == null || rule == null || name == null || kind == null) return null;
    const act = async (work: () => Promise<unknown>, closes: boolean) => {
      setBusy(true);
      setFailed(null);
      try {
        await work();
        onChanged();
        if (closes) onClose();
      } catch (err) {
        setFailed({ id, message: (err as Error).message });
      } finally {
        setBusy(false);
      }
    };
    const screen = kind === "screen" ? (rule as ScreenRule) : null;
    const draft = screen?.status === "draft";
    const ratify = draft && me?.role === "approver" && screen.author !== me.user_id;
    return {
      title: name,
      detail: kind === "alert" ? "Alert rule" : "Screen rule",
      clearOnEscape: onClose,
      actions: draft && (ratify || canWrite) ? (
        <>
          {ratify && <button type="button" disabled={busy} onClick={() => act(() => screenRulesApi.ratify(screen), false)}>Ratify</button>}
          {canWrite && <button type="button" className="secondary" disabled={busy} onClick={() => act(() => screenRulesApi.remove(screen), true)}>Delete</button>}
        </>
      ) : undefined,
      tabs: {
        checks: (
          <div className="rules-check">
            <dl>
              <dt>Condition</dt><dd>{condition}</dd>
              <dt>Kind</dt><dd>{kind === "alert" ? "Alert" : "Screen"}</dd>
            </dl>
            {screen && <p>Author {screen.author}</p>}
            {screen?.ratified_by && <p>Ratified by {screen.ratified_by}</p>}
            {kind === "alert" && <a href="#/portfolio-monitoring/monitoring">Edit in Alerts</a>}
            {error && <p className="error-text" role="alert">{error}</p>}
            <button type="button" className="secondary" onClick={onClose}>Close rule</button>
          </div>
        ),
      },
    };
  }, [id, rule, name, condition, kind, me, canWrite, busy, error, onClose, onChanged]);
}
