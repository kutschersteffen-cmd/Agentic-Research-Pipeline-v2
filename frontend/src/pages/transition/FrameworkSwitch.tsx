import "../../styles/frameworks.css";
import type { FrameworkSummary } from "../../lib/frameworks";

/** One button per framework with a live version; the choice lives in the address as `?fw=` (spec design-studio-part2). */
export function FrameworkSwitch({ frameworks, chosen, onSelect }: { frameworks: FrameworkSummary[]; chosen: string; onSelect: (id: string) => void }) {
  return (
    <div className="fw-switch fw-switch-screen" role="group" aria-label="Framework">
      {frameworks.map((f) => (
        <button key={f.framework_id} type="button" aria-pressed={f.framework_id === chosen} onClick={() => onSelect(f.framework_id)}>{f.name}</button>
      ))}
    </div>
  );
}
