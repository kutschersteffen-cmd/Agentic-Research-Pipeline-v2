import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ProposedTag } from "../../../components/ProposedTag";
import { CASE_APPROVED, CASE_WAITING, calcApi, calcKeys, numberText, objectText, valueText, whenStepEnds, type CalcCase, type CaseDecision } from "../../../lib/argusCalculations";
import { errorDetail } from "../../../lib/barrier";
import { useMe } from "../../../lib/reviewer";

/** What the case changes, in words: what the second person decides on. */
function Changes({ c }: { c: CalcCase }) {
  const inputs = c.result?.inputs ?? [];
  const lines = Object.entries(c.body.values ?? {}).map(([key, v]) => {
    const [fieldId, at] = key.split("@");
    const input = inputs.find((i) => i.field_id === fieldId && (!at || String(i.year) === at));
    const name = input?.name ?? key;
    if (v.leave_out) return `${name} is left out.`;
    if (v.own !== undefined && v.own !== null) return `${name} is set to ${numberText(Number(v.own), input?.unit)}. Source: ${v.source}`;
    return `${name} takes ${typeof input?.value === "number" ? numberText(input.value, input.unit) : "a value"} of ${input?.object ? objectText(input) : "another run"}.`;
  });
  const parts = Object.entries(c.body.parts ?? {});
  if (c.body.formula) lines.push(`Its own formula: ${c.body.formula}`);
  for (const text of c.body.accepted ?? []) lines.push(`The check “${text}” is accepted.`);
  if (c.result?.state === "check" && c.result.reason) lines.push(`Check: ${c.result.reason}`);
  const types = new Map((c.result?.objects ?? []).map((o) => [o.type_id, o.name]));
  for (const [type, name] of Object.entries(c.body.objects ?? {})) lines.push(`${types.get(type) ?? type}: ${name}`);
  if (!lines.length && !parts.length) return null;
  return (
    <>
      <p className="muted">This case changes:</p>
      <ul className="calc-changes">
        {lines.map((l) => <li key={l}>{l}</li>)}
        {parts.map(([part, choice]) => <li key={part}>{part}: {choice}</li>)}
      </ul>
    </>
  );
}

/** The case of a company that is approved, waits for approval or was suggested by the agent, and what a person may do with it. */
export function CaseNotice({ projectId, calculationId, c, canEdit }: { projectId: string; calculationId: string; c: CalcCase; canEdit: boolean }) {
  const me = useMe();
  const queryClient = useQueryClient();
  const approved = c.state === "approved", suggested = c.state === "suggested";
  const mine = !!me && me.name === c.author;
  const decide = useMutation({
    mutationFn: (decision: CaseDecision) => calcApi.decide(projectId, calculationId, c.case_id, decision),
    onSuccess: async (_, decision) => {
      await queryClient.invalidateQueries({ queryKey: calcKeys.all(projectId) });
      if (decision === "approve" || decision === "end") whenStepEnds(queryClient, projectId);
    },
  });
  const act = (label: string, decision: CaseDecision, secondary = false) => (
    <button type="button" className={secondary ? "secondary" : undefined} disabled={decide.isPending} onClick={() => decide.mutate(decision)}>{label}</button>
  );
  return (
    <section className={suggested ? "calc-case calc-proposal" : "calc-case"} data-box={suggested ? "agent" : undefined} aria-label={suggested ? "Case suggested by the agent" : approved ? CASE_APPROVED : CASE_WAITING}>
      {suggested && <ProposedTag>Proposed</ProposedTag>}
      <p className="muted">{c.author}: {c.reason}</p>
      <Changes c={c} />
      {!approved && c.result && <p>With this case: <b>{valueText(c.result)}</b></p>}
      {canEdit && (
        <div className="calc-row">
          {suggested ? <>{act("Use it", "take")}{act("Discard", "discard", true)}</> : approved ? act("Return to the general formula", "end", true) : (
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
