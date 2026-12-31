import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import type { AlertRule } from "../../../types";
import { EVERY_PORTFOLIO, RULE_KINDS, isPerCompany, kindOf, portfoliosOf, storedThreshold, typedThreshold, type NamedPortfolio } from "./alerts";
import { alertReads, saveRule } from "./queries";
import { failedLine } from "../../../lib/storing";

/** Adds a rule, or changes `rule`. A rule of a shape the form does not offer keeps its shape. */
export function RulePanel({ rule, condition, portfolios, holdingsAccess, onClose }: {
  rule?: AlertRule;
  condition?: string;
  portfolios: NamedPortfolio[];
  /** Without it only rules about single companies' values can be stored. */
  holdingsAccess: boolean;
  onClose: () => void;
}) {
  const kinds = holdingsAccess ? RULE_KINDS : RULE_KINDS.filter((kind) => isPerCompany(kind.shape.rule_type));
  const ownShape = rule && !kindOf(rule);
  const [name, setName] = useState(rule?.name ?? "");
  const [kindId, setKindId] = useState((rule && kindOf(rule)?.id) ?? kinds[0].id);
  const [threshold, setThreshold] = useState(rule ? String(typedThreshold(rule)) : "");
  const [scope, setScope] = useState(rule?.portfolio_ids ?? []);
  const kind = RULE_KINDS.find((k) => k.id === kindId)!;
  const shape = ownShape ? rule : kind.shape;
  const unit = shape.rule_type === "concentration_threshold" ? "%" : ownShape ? undefined : kind.unit;
  const perCompany = isPerCompany(shape.rule_type);

  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: async () => {
      await saveRule({
        ...(rule ?? { severity: "medium" as const, enabled: true }),
        rule_type: shape.rule_type,
        field_id: shape.field_id,
        comparator: shape.comparator,
        name: name.trim(),
        threshold_value: storedThreshold(shape.rule_type, Number(threshold)),
        portfolio_ids: perCompany ? [] : scope,
      });
      await queryClient.invalidateQueries(alertReads);
    },
    onSuccess: onClose,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const scopeId = perCompany ? "" : scope.length > 1 ? "several" : scope[0] ?? "";
  return (
    <SidePanel title={rule ? "Edit rule" : "New rule"} tab="Rule" onClose={onClose}>
      <form className="wg-edit" onSubmit={submit}>
        <label className="wg-field">Name
          <input type="text" value={name} maxLength={200} required onChange={(e) => setName(e.target.value)} />
        </label>
        {ownShape
          ? <p className="muted">{condition}</p>
          : (
            <label className="wg-field">Raise an alert when
              <select value={kindId} onChange={(e) => setKindId(e.target.value)}>
                {kinds.map((kind) => <option key={kind.id} value={kind.id}>{kind.when}</option>)}
              </select>
            </label>
          )}
        <label className="wg-field">{unit ? `Threshold (${unit})` : "Threshold"}
          <input type="number" step="any" value={threshold} required onChange={(e) => setThreshold(e.target.value)} />
        </label>
        <label className="wg-field">Applies to
          <select value={scopeId} onChange={(e) => setScope(e.target.value ? [e.target.value] : [])}>
            <option value="">{EVERY_PORTFOLIO}</option>
            {scopeId === "several" && <option value="several" disabled>{portfoliosOf({ ...rule!, portfolio_ids: scope }, portfolios)}</option>}
            {!perCompany && portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option>)}
          </select>
        </label>
        {perCompany && <p className="muted">Checks every company, also those that no portfolio holds.</p>}
        <button type="submit" className="wg-done" disabled={save.isPending || !name.trim() || !threshold} aria-busy={save.isPending}>{rule ? "Save rule" : "Add rule"}</button>
        {save.isError && <p className="error-text" role="alert">{failedLine(save.error, (e) => `The rule was not saved. ${detailOf(e)}`)}</p>}
      </form>
    </SidePanel>
  );
}
