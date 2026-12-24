import { dayMonth } from "../../../lib/issuer360";
import type { Engagement } from "./stewardshipPage";

/** The five steps with the day each was reached; the ones still to come are rings. */
export function Steps({ engagement: e }: { engagement: Pick<Engagement, "steps"> & { step: string | null } }) {
  const at = e.steps.findIndex((s) => s.name === e.step);
  return (
    <ol className="st-steps" aria-label="Steps">
      {e.steps.map((s, i) => (
        <li key={s.name} data-done={i <= at || undefined} aria-current={i === at ? "step" : undefined}>
          <b>{s.name}</b>{s.date && i <= at && <span>{dayMonth(s.date)}</span>}
        </li>
      ))}
    </ol>
  );
}
