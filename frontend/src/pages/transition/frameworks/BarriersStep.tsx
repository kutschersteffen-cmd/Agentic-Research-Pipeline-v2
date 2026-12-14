import { PILLARS, type Pillars } from "../../../lib/frameworks";

/** Step 3: the four barrier pillars with the criteria of the framework's project. They are read here and edited, rated
 * and ratified on the Barriers page. */
export function BarriersStep({ pillars, frameworkId }: { pillars: Pillars | undefined; frameworkId: string | undefined }) {
  return (
    <div className="fw-pillars">
      {PILLARS.map(([key, label]) => {
        const criteria = pillars?.[key] ?? [];
        return (
          <section key={key} aria-label={label}>
            <h2>{label}</h2>
            {criteria.length === 0 ? <p className="muted">No criteria yet.</p> : (
              <ul>
                {criteria.map((text, i) => <li key={i}>{text}</li>)}
              </ul>
            )}
          </section>
        );
      })}
      {frameworkId && <p><a href={`#/transitionBarrier?fw=${frameworkId}`}>Edit on the Barriers page</a></p>}
    </div>
  );
}
