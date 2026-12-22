import "../../styles/argusProjectRules.css";
import { useEffect, useState } from "react";
import { FieldsTable, ReviewSection } from "../../pages/ArgusProjectRules";
import { flowRulesApi, withRules } from "../../lib/argusFlowRules";
import { projectHref, rulesChange } from "../../lib/argusProjects";
import type { ArgusFlow as Flow, DataPointSchema, ReviewRules } from "../../types";
import { RulesList } from "../RulesList";

const NO_REVIEW: ReviewRules = { sample_pct: 0, always_review_fields: [] };

/** The rules of an extraction: its schema's checks, thresholds and rules, with what this extraction changes on them. A change is
 * saved on the extraction, never on the schema. An extraction of a project shows the project's rules, to read only. */
export function FlowRules({ flow, schema, busy, act, onDirty }: {
  flow: Flow; schema: DataPointSchema; busy: boolean; act: (fn: () => Promise<Flow | void>) => void; onDirty: (dirty: boolean) => void;
}) {
  const review: ReviewRules = { ...NO_REVIEW, ...((flow.project_id ? flow.project_review : flow.review_rules) as Partial<ReviewRules> | null) };
  const stored = withRules(schema, flow.field_rules);
  const key = JSON.stringify([schema.schema_id, schema.version, flow.field_rules, review]);
  const [draft, setDraft] = useState(stored);
  const [draftReview, setDraftReview] = useState(review);
  // what was saved, or another schema, is the new starting point
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { setDraft(stored); setDraftReview(review); }, [key]);
  const fixed = busy || !!flow.project_id;
  const dirty = Object.keys(rulesChange(stored, draft)).length > 0 || JSON.stringify(draftReview) !== JSON.stringify(review);
  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  const changed = Object.keys(flow.field_rules ?? {}).length > 0 || !!flow.review_rules;
  const save = (next: DataPointSchema, r: ReviewRules) => act(() => flowRulesApi.save(flow.flow_id, rulesChange(schema, next), r));

  return (
    <div className="aprj argus-flow-rules">
      {flow.project_id
        ? <p className="muted">This extraction uses the rules of its project. <a href={projectHref(flow.project_id, "rules")}>Change them in the project</a></p>
        : <p className="muted">A value that breaks a check or a rule goes to review. Changes here apply to this extraction only; the schema stays as it is.</p>}
      <section aria-label="Checks per field">
        <h3 className="aprj-sub">Checks per field</h3>
        <FieldsTable schema={draft} disabled={fixed} onField={(id, next) => setDraft({ ...draft, fields: draft.fields.map((f) => (f.field_id === id ? next(f) : f)) })} />
      </section>
      <RulesList schema={draft} waiting={[]} busy={false} disabled={fixed} onChange={(c) => setDraft(c.schema)} />
      <ReviewSection fields={draft.fields} review={draftReview} disabled={fixed} onChange={setDraftReview} />
      {!flow.project_id && (
        <div className="row-actions aprj-save">
          <button type="button" className="primary-button" disabled={busy || !dirty} onClick={() => save(draft, draftReview)}>Save rules</button>
          <button type="button" className="btn-ghost" disabled={busy || !(changed || dirty)} onClick={() => (changed ? save(schema, NO_REVIEW) : (setDraft(stored), setDraftReview(review)))}>Back to the schema's rules</button>
          <span className="muted" role="status">{dirty ? "Not saved yet." : changed ? "Saved for this extraction." : ""}</span>
        </div>
      )}
    </div>
  );
}
