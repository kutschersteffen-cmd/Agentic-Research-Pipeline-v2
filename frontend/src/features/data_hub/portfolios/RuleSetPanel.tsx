import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { READY_MADE_SETS, activeRules, ruleName, ruleSetsQuery, saveRuleSet, type RulesInUse } from "./exclusions";
import type { Position } from "./figures";
import { Icon } from "../../../components/Icon";
import { failedLine } from "../../../lib/storing";

/** Saves the active rules under a name, for everybody. A name that exists already is replaced. */
export function RuleSetPanel({ inUse, positions, onSaved, onClose }: { inUse: RulesInUse; positions: Position[]; onSaved: (name: string) => void; onClose: () => void }) {
  const ready = READY_MADE_SETS.map((set) => set.name);
  const [typed, setTyped] = useState(ready.includes(inUse.set) ? "" : inUse.set);
  const name = typed.trim();
  const queryClient = useQueryClient();
  const same = useQuery(ruleSetsQuery).data?.find((set) => set.name === name);
  const rules = activeRules(inUse);
  const save = useMutation({
    mutationFn: async () => {
      await saveRuleSet({ id: same?.id ?? crypto.randomUUID(), name, rules, redistribute: inUse.redistribute });
      await queryClient.invalidateQueries({ queryKey: ruleSetsQuery.queryKey });
    },
    onSuccess: () => onSaved(name),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const taken = ready.includes(name);
  return (
    <SidePanel title="Save rule set" tab="Rule set" onClose={onClose}>
      <form className="wg-edit" onSubmit={submit}>
        <label className="wg-field">Name
          <input type="text" value={typed} maxLength={200} required onChange={(e) => { setTyped(e.target.value); save.reset(); }} />
        </label>
        <p className="muted">{`Contains ${rules.length} rules that everybody can use:`}</p>
        <ul className="pf-contains">{rules.map((rule) => <li key={`${rule.criterion} ${rule.value}`}>{ruleName(rule, positions)}</li>)}</ul>
        {taken && <p className="error-text" role="alert">A ready-made rule set has this name. Choose another one.</p>}
        {same && !save.isSuccess && <p className="muted">{`This replaces the saved rule set "${same.name}".`}</p>}
        <button type="submit" className="wg-done" disabled={save.isPending || taken || !name} aria-busy={save.isPending}><Icon name="Save" />Save</button>
        {save.isSuccess && <p role="status">{`Saved as "${name}". You can pick it under Rule set.`}</p>}
        {save.isError && <p className="error-text" role="alert">{failedLine(save.error, (e) => `The rule set was not saved. ${detailOf(e)}`)}</p>}
      </form>
    </SidePanel>
  );
}
