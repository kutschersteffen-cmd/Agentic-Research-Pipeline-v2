import { PILLARS } from "../../../lib/frameworks";
import type { StepProps } from "./ThemeStep";

/** Step 3: the four barrier pillars, each with the criteria that decide whether the theme is feasible. */
export function BarriersStep({ fields, set, locked }: StepProps) {
  const change = (key: (typeof PILLARS)[number][0], list: string[]) => set({ pillars: { ...fields.pillars, [key]: list } });
  return (
    <div className="fw-pillars">
      {PILLARS.map(([key, label]) => {
        const criteria = fields.pillars[key];
        return (
          <section key={key} aria-label={label}>
            <h2>{label}</h2>
            <ul>
              {criteria.map((text, i) => (
                <li key={i}>
                  <input aria-label={`${label} criterion ${i + 1}`} value={text} disabled={locked}
                    onChange={(e) => change(key, criteria.map((c, j) => (j === i ? e.target.value : c)))} />
                  {!locked && <button type="button" className="secondary" aria-label={`Remove criterion ${i + 1} from ${label}`} onClick={() => change(key, criteria.filter((_, j) => j !== i))}>Remove</button>}
                </li>
              ))}
            </ul>
            {!locked && <button type="button" className="secondary" onClick={() => change(key, [...criteria, ""])}>Add criterion</button>}
          </section>
        );
      })}
    </div>
  );
}
