import { useId, useState } from "react";
import { Icon } from "../../components/Icon";
import type { Step } from "./answer";
import { StepList } from "./StepList";

/** What ARP did for an answer, in one line above it; a press shows the steps. */
export function StepsLine({ steps }: { steps: Step[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (steps.length === 0) return null;
  const seconds = Math.round(steps.reduce((sum, s) => sum + (s.seconds ?? 0), 0));
  return (
    <div className="ag-stepline">
      <button type="button" className="link-button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}><Icon name="Deeper" />{steps.length} {steps.length === 1 ? "step" : "steps"}{seconds > 0 && `, ${seconds} s`}</button>
      <div id={id} hidden={!open}>{open && <StepList steps={steps} />}</div>
    </div>
  );
}
