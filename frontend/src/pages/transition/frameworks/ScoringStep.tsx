import { Fragment, Suspense, lazy, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import {
  ACTIONS, BARRIER_VALUES, COMPARATORS, FEASIBILITY, PILLARS, thenText, weightTotal, whenText,
  type Scoring, type ScoringRule,
} from "../../../lib/frameworks";
import { WhatIfPane } from "../../../components/DsWhatIfPane";
import type { StepProps } from "./ThemeStep";
import { ComponentMetrics, useMetricFields } from "./scoring/ComponentMetrics";
import { RatingArchitectHeader } from "./scoring/RatingArchitectHeader";
import { RatingScaleEditor } from "./scoring/RatingScaleEditor";
import "../../../styles/ratingArchitect.css";

const CanvasBuilder = lazy(() => import("./scoring/CanvasBuilder").then((m) => ({ default: m.CanvasBuilder })));

interface Choice {
  id: string;
  name: string;
}

/** What a rule can read: the schema's indicators and the semantic catalog's metrics, by id and name. */
function useReadable(schemaId: string | null) {
  const metrics = useQuery({ queryKey: ["semantic-metrics"], queryFn: async () => unwrap(await typedApi.GET("/api/semantic/metrics")) });
  const schema = useQuery({
    queryKey: ["framework-schema-fields", schemaId],
    enabled: !!schemaId,
    queryFn: async () => (await api.getSchema(schemaId!).catch(() => api.getPreset(schemaId!))).fields,
  });
  const indicators: Choice[] = (schema.data ?? []).map((f) => ({ id: f.field_id, name: f.name }));
  const catalog: Choice[] = (metrics.data ?? []).filter((m) => !m.retired).map((m) => ({ id: m.field_id, name: m.name }));
  const names = Object.fromEntries([...indicators, ...catalog].map((c) => [c.id, c.name]));
  return { indicators, catalog, names };
}

// The engine gives a "metric" rule no value yet (part 2), so the new-rule form does not offer it; stored ones still show.
const READS: [ScoringRule["reads"], string][] = [["indicator", "Indicator"], ["metric", "Metric"], ["barrier", "Barrier"], ["feasibility", "Feasibility"]];
const FEASIBILITY_FIELDS: Choice[] = FEASIBILITY.map(([id, name]) => ({ id, name }));
const BARRIER_FIELDS: Choice[] = [...PILLARS.map(([id, name]) => ({ id: id as string, name })), { id: "any_pillar", name: "Any pillar" }];

function RuleForm({ options, grades, onAdd }: { options: Record<ScoringRule["reads"], Choice[]>; grades: string[]; onAdd: (rule: ScoringRule) => void }) {
  const [reads, setReads] = useState<ScoringRule["reads"]>("indicator");
  const [field, setField] = useState("");
  const [comparator, setComparator] = useState<ScoringRule["comparator"]>("gt");
  const [value, setValue] = useState("");
  const [action, setAction] = useState<ScoringRule["action"]>("cap");
  const [amount, setAmount] = useState("");
  const fields = options[reads];
  const chosen = fields.some((f) => f.id === field) ? field : fields[0]?.id ?? "";
  const needsValue = comparator !== "missing" && comparator !== "present";
  const barrierValue = value || BARRIER_VALUES[0];
  const filled = (!needsValue || reads === "barrier" || value.trim() !== "") && (action === "set_grade" || amount.trim() !== "");
  const submit = () => {
    const typed = reads === "barrier" ? barrierValue : Number.isFinite(Number(value)) && value !== "" ? Number(value) : value;
    onAdd({
      reads, field: chosen, comparator, value: needsValue ? typed : null, action,
      amount: action === "set_grade" ? amount || grades[0] : Number(amount),
      logic: "AND", conditions: [],
    });
    setValue("");
    setAmount("");
  };
  return (
    <div className="fw-rule-form" role="group" aria-label="New rule">
      <label className="field-label">Reads
        <select aria-label="Reads" value={reads} onChange={(e) => { setReads(e.target.value as ScoringRule["reads"]); setField(""); setValue(""); }}>
          {READS.filter(([id]) => id !== "metric").map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      <label className="field-label">Field
        <select aria-label="Field" value={chosen} onChange={(e) => setField(e.target.value)}>
          {fields.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select>
      </label>
      <label className="field-label">Comparator
        <select aria-label="Comparator" value={comparator} onChange={(e) => setComparator(e.target.value as ScoringRule["comparator"])}>
          {COMPARATORS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      {needsValue && reads === "barrier" && (
        <label className="field-label">Value
          <select aria-label="Value" value={barrierValue} onChange={(e) => setValue(e.target.value)}>
            {BARRIER_VALUES.map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
      )}
      {needsValue && reads !== "barrier" && (
        <label className="field-label">Value
          <input value={value} onChange={(e) => setValue(e.target.value)} />
        </label>
      )}
      <label className="field-label">Then
        <select aria-label="Then" value={action} onChange={(e) => setAction(e.target.value as ScoringRule["action"])}>
          {ACTIONS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      {action === "set_grade" ? (
        <label className="field-label">Grade
          <select aria-label="Grade" value={amount || grades[0]} onChange={(e) => setAmount(e.target.value)}>
            {grades.map((g) => <option key={g} value={g}>{g}</option>)}
          </select>
        </label>
      ) : (
        <label className="field-label">Amount
          <input type="number" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
      )}
      <button type="button" disabled={!chosen || !filled} onClick={submit}>Add this rule</button>
    </div>
  );
}

function Components({ scoring, change, locked, projectId }: { scoring: Scoring; change: (s: Scoring) => void; locked: boolean; projectId?: string }) {
  const total = weightTotal(scoring);
  const [editing, setEditing] = useState<string | null>(null);
  const fields = useMetricFields(projectId);
  const used = new Set(scoring.components.flatMap((c) => (c.metrics ?? []).map((m) => m.field_id)));
  const edit = (i: number, patch: Partial<Scoring["components"][number]>) =>
    change({ ...scoring, components: scoring.components.map((c, j) => (j === i ? { ...c, ...patch } : c)) });
  return (
    <section aria-label="Components">
      <div className="fw-section-head">
        <h2>Components</h2>
        <span className="fw-total" data-warn={total !== 100 || undefined}>Total {total}</span>
      </div>
      <div className="fw-scroll">
        <table className="data-table">
          <thead><tr><th>Component</th><th>Weight</th><th>Built from</th>{!locked && <th><span className="sr-only">Actions</span></th>}</tr></thead>
          <tbody>
            {scoring.components.map((c, i) => (
              <Fragment key={c.id}>
                <tr>
                  <td><input aria-label={`Name of ${c.name}`} value={c.name} disabled={locked} onChange={(e) => edit(i, { name: e.target.value })} /></td>
                  <td><input type="number" aria-label={`${c.name} weight`} value={c.weight} disabled={locked} onChange={(e) => edit(i, { weight: Number(e.target.value) })} /></td>
                  <td>{(c.metrics ?? []).length ? (c.metrics ?? []).map((m) => m.field_id).join(", ") : <span className="muted">No metrics</span>}</td>
                  {!locked && (
                    <td>
                      <div className="fw-row-actions">
                        <button type="button" className="secondary" aria-label={`Edit metrics of ${c.name}`} aria-expanded={editing === c.id} onClick={() => setEditing(editing === c.id ? null : c.id)}>Edit metrics</button>
                        <button type="button" className="secondary" aria-label={`Remove ${c.name}`} onClick={() => change({ ...scoring, components: scoring.components.filter((_, j) => j !== i) })}>Remove</button>
                      </div>
                    </td>
                  )}
                </tr>
                {!locked && editing === c.id && (
                  <tr><td colSpan={4}><ComponentMetrics name={c.name} metrics={c.metrics ?? []} used={used} fields={fields} onChange={(metrics) => edit(i, { metrics })} /></td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {!locked && (
        <button type="button" className="secondary" onClick={() => change({ ...scoring, components: [...scoring.components, { id: `component_${scoring.components.length + 1}_${Date.now()}`, name: "New component", weight: 0, metrics: [] }] })}>
          Add component
        </button>
      )}
    </section>
  );
}

function Rules({ scoring, change, locked, names, options }: { scoring: Scoring; change: (s: Scoring) => void; locked: boolean; names: Record<string, string>; options: Record<ScoringRule["reads"], Choice[]> }) {
  const [adding, setAdding] = useState(false);
  const move = (i: number, by: number) => {
    const rules = [...scoring.rules];
    [rules[i], rules[i + by]] = [rules[i + by], rules[i]];
    change({ ...scoring, rules });
  };
  return (
    <section aria-label="Rules">
      <div className="fw-section-head">
        <h2>Rules</h2>
        {!locked && <button type="button" className="secondary" onClick={() => setAdding(true)}>Add rule</button>}
      </div>
      <p className="help-text">Rules run in this order after the components. Each one: when a condition holds, then an action on the score or the grade.</p>
      {adding && !locked && (
        <RuleForm options={options} grades={scoring.grades.map((g) => g.grade)} onAdd={(rule) => { change({ ...scoring, rules: [...scoring.rules, rule] }); setAdding(false); }} />
      )}
      <div className="fw-scroll">
        <table className="data-table" aria-label="Scoring rules">
          <thead><tr><th>#</th><th>Reads</th><th>When</th><th>Then</th>{!locked && <th><span className="sr-only">Order</span></th>}</tr></thead>
          <tbody>
            {scoring.rules.map((r, i) => (
              <tr key={i}>
                <td>{i + 1}</td>
                <td>{READS.find(([id]) => id === r.reads)?.[1]}</td>
                <td>{whenText(r, names)}</td>
                <td><b>{thenText(r)}</b></td>
                {!locked && (
                  <td>
                    <div className="fw-row-actions">
                    <button type="button" className="secondary" aria-label={`Move rule ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}>Up</button>
                    <button type="button" className="secondary" aria-label={`Move rule ${i + 1} down`} disabled={i === scoring.rules.length - 1} onClick={() => move(i, 1)}>Down</button>
                    <button type="button" className="secondary" aria-label={`Remove rule ${i + 1}`} onClick={() => change({ ...scoring, rules: scoring.rules.filter((_, j) => j !== i) })}>Remove</button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Step 4: Rating Architect (architectures, custom Rating Scale, optional Visual DAG Canvas) + rules + company try-on (the What-If tab).
 * `architecture` is false on the Scoring screen: the Rating Architecture is on the framework's step 4 only (spec workbench-shell 3.6). */
export function ScoringStep({ fields, set, locked, frameworkId, projectId, architecture = true }: StepProps & { frameworkId?: string; projectId?: string; architecture?: boolean }) {
  const { indicators, catalog, names } = useReadable(fields.schema_id);
  const options = { indicator: indicators, metric: catalog, barrier: BARRIER_FIELDS, feasibility: FEASIBILITY_FIELDS };
  const change = (scoring: Scoring) => set({ scoring });
  const isCanvas = (fields.scoring.architecture ?? "pillar") === "canvas";
  return (
    <div className="fw-scoring">
      {architecture && <RatingArchitectHeader scoring={fields.scoring} change={change} locked={locked} />}
      {isCanvas ? (
        <Suspense fallback={<p className="muted">Loading Visual Rating Canvas…</p>}>
          <CanvasBuilder
            graph={fields.scoring.canvas_graph ?? { nodes: [], edges: [] }}
            onChange={(canvas_graph) => change({ ...fields.scoring, canvas_graph })}
            locked={locked}
          />
        </Suspense>
      ) : (
        <Components scoring={fields.scoring} change={change} locked={locked} projectId={projectId} />
      )}
      <Rules scoring={fields.scoring} change={change} locked={locked} names={names} options={options} />
      <RatingScaleEditor scoring={fields.scoring} change={change} locked={locked} />
      {frameworkId && !locked && <WhatIfPane frameworkId={frameworkId} scoring={fields.scoring} />}
    </div>
  );
}
