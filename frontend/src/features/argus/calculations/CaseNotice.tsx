import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CASE_APPROVED, CASE_WAITING, calcApi, calcKeys, valueText, whenStepEnds, type CalcCase } from "../../../lib/argusCalculations";
import { errorDetail } from "../../../lib/barrier";
import { useMe } from "../../../lib/reviewer";

/** The case of a company that is approved or waits for approval, and what a person may do with it. */
export function CaseNotice({ projectId, calculationId, c, canEdit }: { projectId: string; calculationId: string; c: CalcCase; canEdit: boolean }) {
  const me = useMe();
  const queryClient = useQueryClient();
  const approved = c.state === "approved";
  const mine = !!me && me.name === c.author;
  const decide = useMutation({
    mutationFn: (decision: "approve" | "reject" | "withdraw" | "end") => calcApi.decide(projectId, calculationId, c.case_id, decision),
    onSuccess: async (_, decision) => {
      await queryClient.invalidateQueries({ queryKey: calcKeys.all(projectId) });
      if (decision === "approve" || decision === "end") whenStepEnds(queryClient, projectId);
    },
  });
  const act = (label: string, decision: "approve" | "reject" | "withdraw" | "end", secondary = false) => (
    <button type="button" className={secondary ? "secondary" : undefined} disabled={decide.isPending} onClick={() => decide.mutate(decision)}>{label}</button>
  );
  return (
    <section className="calc-case" aria-label={approved ? CASE_APPROVED : CASE_WAITING}>
      <p className="muted">{c.author}: {c.reason}</p>
      {!approved && c.result && <p>With this case: <b>{valueText(c.result)}</b></p>}
      {canEdit && (
        <div className="calc-row">
          {approved ? act("Return to the general formula", "end", true) : (
            <>
              {(!mine || me?.approves_own) && <>{act("Approve", "approve")}{act("Reject", "reject", true)}</>}
              {mine && act("Take back", "withdraw", true)}
            </>
          )}
        </div>
      )}
      {decide.isError && <p className="error-text" role="alert">{errorDetail(decide.error)}</p>}
    </section>
  );
}
