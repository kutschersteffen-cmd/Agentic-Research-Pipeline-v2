import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import type { AlertRule, S } from "../../../types";
import { alertReads, clearAlerts, deleteRule } from "./queries";
import { Icon } from "../../../components/Icon";
import { failedLine, lastError } from "../../../lib/storing";

/** Deletes a rule. Its live alerts have to be decided first, all with one status and one reason. */
export function DeleteRulePanel({ rule, live, onDeleted, onClose }: { rule: AlertRule; live: number; onDeleted: () => void; onClose: () => void }) {
  const [status, setStatus] = useState<S["ClearAlertsRequest"]["status"]>("resolved");
  const [reason, setReason] = useState("");
  const queryClient = useQueryClient();
  const reload = () => queryClient.invalidateQueries(alertReads);
  const clear = useMutation({ mutationFn: () => clearAlerts(rule.rule_id, { status, reason: reason.trim() }), onSuccess: reload });
  const remove = useMutation({ mutationFn: () => deleteRule(rule.rule_id), onSuccess: () => { onDeleted(); return reload(); } });
  const failure = lastError(clear, remove);
  return (
    <SidePanel title="Delete rule" tab="Rule" onClose={onClose}>
      <div className="wg-edit">
        {live > 0
          ? (
            <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); clear.mutate(); }}>
              <p>{`This rule has ${live} live alerts. Clear them first.`}</p>
              <label className="wg-field">Status
                <select value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
                  <option value="resolved">Resolved</option>
                  <option value="false_positive">False positive</option>
                </select>
              </label>
              <label className="wg-field">Reason<input type="text" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
              <button type="submit" className="wg-done" disabled={clear.isPending} aria-busy={clear.isPending}>Clear alerts</button>
            </form>
          )
          : (
            <>
              <p>{`Delete "${rule.name}"? It raises no new alerts then.`}</p>
              <div className="wg-actions">
                <button type="button" className="wg-button" autoFocus={!clear.isIdle} disabled={remove.isPending} aria-busy={remove.isPending} onClick={() => remove.mutate()}><Icon name="Remove" />Delete</button>
                <button type="button" className="wg-button" onClick={onClose}>Keep</button>
              </div>
            </>
          )}
        {failure && <p className="error-text" role="alert">{failedLine(failure, (e) => `That did not work. ${detailOf(e)}`)}</p>}
      </div>
    </SidePanel>
  );
}
