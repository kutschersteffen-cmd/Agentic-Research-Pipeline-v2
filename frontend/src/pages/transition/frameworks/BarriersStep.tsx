import { useQuery } from "@tanstack/react-query";
import { PILLARS, type Fields } from "../../../lib/frameworks";
import { CLIMATE_FRAMEWORK } from "../../../lib/frameworkAssess";
import { barriersApi, groupByPillar, type BarrierCriterion } from "../../../lib/frameworkBarriers";

/** Step 3: the criteria of the framework's project by pillar, read-only; they are added, rated and ratified on the
 * Barriers page. A Climate transition draft also files its bundled Demand & Economics criteria under a pillar. */
export function BarriersStep({ frameworkId, fields, set, locked }: { frameworkId: string | undefined; fields: Fields; set: (patch: Partial<Fields>) => void; locked: boolean }) {
  const q = useQuery({ queryKey: ["framework-barriers", frameworkId], queryFn: () => barriersApi.get(frameworkId!), enabled: !!frameworkId });
  const criteria = q.data?.criteria ?? [];
  const own = criteria.filter((c) => c.status !== "bundled");
  const bundledDemandAndEconomics = criteria.filter((c) => c.status === "bundled" && (c.pillar === "demand" || c.pillar === "economics"));
  return (
    <div className="fw-pillars">
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {groupByPillar(own).map((group) => (
        <section key={group.label} aria-label={group.label}>
          <h2>{group.label}</h2>
          {group.rows.length === 0 ? <p className="muted">No criteria yet.</p> : (
            <ul>
              {group.rows.map((c) => <li key={c.code}>{c.criterion} <span className="mono muted">{c.code}</span></li>)}
            </ul>
          )}
        </section>
      ))}
      {frameworkId === CLIMATE_FRAMEWORK && bundledDemandAndEconomics.length > 0 && (
        <section aria-label="Bundled Demand and Economics criteria">
          <h2>Bundled Demand &amp; Economics criteria</h2>
          <ul className="fw-pick">
            {bundledDemandAndEconomics.map((c) => <PillarChoice key={c.code} c={c} fields={fields} set={set} locked={locked} />)}
          </ul>
        </section>
      )}
      {frameworkId && <p><a href={`#/transitionBarrier?fw=${frameworkId}`}>Edit on the Barriers page</a></p>}
    </div>
  );
}

function PillarChoice({ c, fields, set, locked }: { c: BarrierCriterion; fields: Fields; set: (patch: Partial<Fields>) => void; locked: boolean }) {
  const chosen = fields.pillar_map[c.code] ?? "demand";
  return (
    <li>
      <span>{c.criterion} <span className="mono muted">{c.code}</span></span>
      <select aria-label="Pillar" value={chosen} disabled={locked} onChange={(e) => set({ pillar_map: { ...fields.pillar_map, [c.code]: e.target.value } })}>
        {PILLARS.filter(([key]) => key === "demand" || key === "economics").map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </li>
  );
}
