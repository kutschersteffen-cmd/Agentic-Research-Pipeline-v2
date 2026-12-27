import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LoadError } from "../../../components/LoadError";
import { foundShare, rightShare } from "../../../lib/accuracy";
import { projectApi, projectKeys } from "../../../lib/argusProjects";
import { errorDetail } from "../../../lib/barrier";
import { when } from "../../../lib/runs";
import { useConfirm } from "../../../lib/useConfirm";
import type { FinalCheck as Check } from "../../../types";

function stateOf({ openings, project_rev: rev, waits_for: waits }: Check): string {
  if (openings.length === 0) return `Closed. It has not been opened yet.${waits ? ` ${waits}` : ""}`;
  const times = openings.length === 1 ? "Opened once." : `Opened ${openings.length} times. Each opening makes the result less independent.`;
  return openings[0].project_rev === rev ? times : `${times} The setup has changed since.${waits ? ` ${waits}` : ""}`;
}

/** The checked values set aside: how many there are, and what the project's runs got right of them once somebody opened the check. */
export function FinalCheck({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const { ask, dialog } = useConfirm();
  const { data: check, isError, error } = useQuery({ queryKey: projectKeys.finalCheck(projectId), queryFn: () => projectApi.finalCheck(projectId), staleTime: 0 });
  const open = useMutation({ mutationFn: () => projectApi.openFinalCheck(projectId), onSuccess: (next) => queryClient.setQueryData(projectKeys.finalCheck(projectId), next) });
  if (isError) return <LoadError what="The final check" error={error} />;
  if (!check || (check.values === 0 && check.openings.length === 0)) return null;
  const question = {
    title: "Open the final check?",
    text: `ARP compares the newest run with the values set aside and shows the result. This is opening number ${check.openings.length + 1}, and it stays on the record. Open it when you are done with changes: whoever changes the setup after seeing the result no longer has an independent test.`,
    yes: "Open", no: "Cancel",
  };
  return (
    <section aria-labelledby="aprj-final">
      <h2 id="aprj-final" className="aprj-sub">Final check</h2>
      <p className="muted">{check.values} checked {check.values === 1 ? "value" : "values"} of {check.companies} {check.companies === 1 ? "company" : "companies"} set aside. The agent never sees them and no comparison counts them, so they show how ARP will read other reports.</p>
      <p>{stateOf(check)}</p>
      {canEdit && !check.waits_for && (
        <div className="row-actions aprj-save">
          <button type="button" className="btn-ghost" disabled={open.isPending} aria-busy={open.isPending} onClick={() => ask(question, () => open.mutate())}>{check.openings.length > 0 ? "Open again" : "Open final check"}</button>
        </div>
      )}
      {open.isError && <p className="error-text" role="alert">{errorDetail(open.error)}</p>}
      {check.openings.length > 0 && (
        <div className="wb-scroll" role="region" aria-label="Openings of the final check" tabIndex={0}>
          <table className="plain-table aprj-variants">
            <thead>
              <tr><th scope="col">Opened</th><th scope="col">Setup version</th><th scope="col">Values</th><th scope="col">Found</th><th scope="col">Right</th><th scope="col">Wrong without review</th></tr>
            </thead>
            <tbody>
              {check.openings.map((o) => (
                <tr key={o.run_id}>
                  <th scope="row">{when(o.opened_at)}<small className="aprj-route aprj-under">{o.opened_by}</small></th>
                  <td className="mono">{o.project_rev}{o.project_rev === check.project_rev && " (now)"}</td>
                  <td className="mono">{o.values}</td>
                  <td className="mono">{foundShare(o.result)}</td>
                  <td className="mono">{rightShare(o.result)}</td>
                  <td className="mono">{o.result.sure_wrong}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {dialog}
    </section>
  );
}
