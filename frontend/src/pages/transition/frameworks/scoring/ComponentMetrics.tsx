import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import { BoardProvider } from "../../../../components/rating/dnd";
import { MetricDetail } from "../../../../components/rating/MetricDetail";
import type { Edit } from "../../../../components/rating/shared";
import { SCALES, newDraft, type Draft, type Metric, type MissingPolicy, type RatingField } from "../../../../lib/ratingBoard";
import { workbench } from "../../../../lib/transitionWorkbench";
import { shownFieldId } from "../../../company/companyQuery";

const MISSING: [MissingPolicy, string][] = [["reweight", "Skip and reweight"], ["score_0", "Counts as 0"], ["exclude", "No score for the component"]];

/** What the picker offers: the Argus fields that have values, and the bundled or ratified indicators of the framework's project. */
export function useMetricFields(projectId: string | undefined): RatingField[] {
  const argus = useQuery({ queryKey: ["rating-fields"], queryFn: () => api.ratingFields() });
  const project = useQuery({ queryKey: ["project-indicators", projectId], enabled: !!projectId, queryFn: () => workbench.indicatorsOf(projectId!) });
  return useMemo(() => {
    const known = new Map<string, RatingField>((Array.isArray(argus.data) ? argus.data : []).map((f) => [f.field_id, f]));
    for (const i of Array.isArray(project.data) ? project.data : []) {
      // A project indicator with listed values has no points to edit here (the rule would be an empty map), so it is not offered.
      if ((i.status !== "ratified" && i.status !== "bundled") || known.has(i.id) || i.data_type === "enum") continue;
      const rule: RatingField["suggested_rule"] = i.data_type === "boolean" ? { type: "yes_no" } : { type: "rank", better: "higher" };
      known.set(i.id, { field_id: i.id, name: i.question || i.id, data_type: i.data_type, unit: null, allowed_values: null, companies_with_value: 0, suggested_rule: rule });
    }
    return [...known.values()].sort((a, b) => a.name.localeCompare(b.name));
  }, [argus.data, project.data]);
}

/** A numeric field starts as a rank (valid at once); thresholds are the analyst's to add, the system never invents them. */
const newMetric = (f: RatingField): Metric => ({
  field_id: f.field_id, weight: 1, missing_policy: "reweight",
  rule: f.suggested_rule.type === "scale" ? { type: "rank", better: "higher" } : f.suggested_rule,
});

/** The rating board's rule editor wants a whole rating; a component's metric is shown to it as a rating of one metric. */
function RuleEditor({ metric, field, onChange }: { metric: Metric; field: RatingField | undefined; onChange: (m: Metric) => void }) {
  const draft: Draft = { ...newDraft(), scale: SCALES["7_band"], pillars: [{ id: "p", name: "Component", weight: 100, combine: "weighted", themes: [{ id: "t", name: "Metrics", weight: 100, combine: "weighted", metrics: [metric] }] }] };
  const replace = (fn: (d: Draft) => Draft) => onChange(fn(draft).pillars[0].themes[0].metrics[0]);
  const set = (fn: (d: Draft) => void) => replace((d) => { const copy = structuredClone(d); fn(copy); return copy; });
  const edit: Edit = { draft, set, replace, begin: () => {}, tweak: set };
  return <MetricDetail edit={edit} field={field} fieldId={metric.field_id} companies={[]} follow={null} standalone />;
}

/** The metrics of one component of a draft: add, remove, weight, what a missing value does, and the rule. `used` holds
 * every field the framework already reads (a field may be read once). */
export function ComponentMetrics({ name, metrics, used, fields, onChange }: {
  name: string; metrics: Metric[]; used: Set<string>; fields: RatingField[]; onChange: (m: Metric[]) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [pick, setPick] = useState("");
  const byId = new Map(fields.map((f) => [f.field_id, f]));
  const offered = fields.filter((f) => !used.has(f.field_id));
  const patch = (i: number, fn: (m: Metric) => Metric) => onChange(metrics.map((m, j) => (j === i ? fn(m) : m)));
  return (
    <section className="fw-metrics" aria-label={`Metrics of ${name}`}>
      <ul className="fw-metric-list">
        {metrics.map((m, i) => (
          <li key={m.field_id}>
            <div className="fw-metric-row">
              <b>{byId.get(m.field_id)?.name ?? shownFieldId(m.field_id)}</b>
              <label className="field-label">Weight
                <input type="number" min={0} aria-label={`${shownFieldId(m.field_id)} weight`} value={m.weight} onChange={(e) => patch(i, (x) => ({ ...x, weight: Math.max(0, Number(e.target.value) || 0) }))} />
              </label>
              <select aria-label={`${shownFieldId(m.field_id)} when missing`} value={m.missing_policy} onChange={(e) => patch(i, (x) => ({ ...x, missing_policy: e.target.value as MissingPolicy }))}>
                {MISSING.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select>
              <button type="button" className="secondary" aria-expanded={open === m.field_id} onClick={() => setOpen(open === m.field_id ? null : m.field_id)}>Rule</button>
              <button type="button" className="secondary" aria-label={`Remove ${shownFieldId(m.field_id)}`} onClick={() => onChange(metrics.filter((_, j) => j !== i))}>Remove</button>
            </div>
            {open === m.field_id && (
              <BoardProvider edit>
                <RuleEditor metric={m} field={byId.get(m.field_id)} onChange={(next) => patch(i, () => next)} />
              </BoardProvider>
            )}
          </li>
        ))}
      </ul>
      <div className="fw-metric-add">
        <select aria-label={`Add a field to ${name}`} value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">Add a field…</option>
          {offered.map((f) => <option key={f.field_id} value={f.field_id}>{f.name}</option>)}
        </select>
        <button type="button" className="secondary" disabled={!pick} onClick={() => { const f = byId.get(pick); if (f) onChange([...metrics, newMetric(f)]); setPick(""); }}>Add metric</button>
      </div>
    </section>
  );
}
