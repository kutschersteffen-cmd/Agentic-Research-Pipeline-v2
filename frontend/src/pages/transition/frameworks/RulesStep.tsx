import { useQuery } from "@tanstack/react-query";
import { screenRulesApi } from "../../../lib/screenRules";
import type { StepProps } from "./ThemeStep";

/** Step 5: the screen rules this framework watches, as toggles. A rule counts once a second person ratifies it. */
export function RulesStep({ fields, set, locked }: StepProps) {
  const rules = useQuery({ queryKey: ["screen-rules"], queryFn: screenRulesApi.list });
  if (rules.isPending) return <p className="muted" role="status">Loading the rules…</p>;
  if (rules.isError) return <p className="error-text" role="alert">The rules could not be loaded: {(rules.error as Error).message}</p>;
  const toggle = (id: string) => set({ rule_ids: fields.rule_ids.includes(id) ? fields.rule_ids.filter((r) => r !== id) : [...fields.rule_ids, id] });
  return (
    <div className="fw-rules">
      {rules.data.length === 0 && <p className="muted">There are no screen rules yet. <a href="#/transition/rules">Add one under Rules</a>.</p>}
      <ul aria-label="Screen rules">
        {rules.data.map((r) => {
          const on = fields.rule_ids.includes(r.rule_id);
          return (
            <li key={r.rule_id}>
              <button type="button" className={on ? undefined : "secondary"} aria-pressed={on} disabled={locked} onClick={() => toggle(r.rule_id)}>
                {r.name}{r.status === "draft" && <>{" "}<span className="fw-draft">Draft</span></>}
              </button>
            </li>
          );
        })}
      </ul>
      <p className="help-text">A draft rule counts once a second person ratifies it.</p>
    </div>
  );
}
