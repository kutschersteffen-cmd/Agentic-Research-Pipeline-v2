import { useEffect, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { ConfirmSignedIn } from "../../../components/ConfirmSignedIn";
import { StepTabs } from "../../../components/StepTabs";
import { apiMessage, isNotFound } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import { newFieldId } from "../../../lib/argusFlow";
import { useStableCallback } from "../../../lib/useStableCallback";
import type { CheckReport, DataPointSchema, FieldDefinition } from "../../../types";
import "./definitions.css";
import { SchemaEditStep } from "./SchemaEditStep";
import { SchemaInUseStep } from "./SchemaInUseStep";
import { SchemaVerifyStep } from "./SchemaVerifyStep";
import { RULEBOOK_SCHEMA_ID, prepareSave } from "./schemaEdit";
import { useSchemaRules } from "./useSchemaRules";

const STEPS = [["start", "Start version"], ["edit", "Edit"], ["verify", "Verify"], ["release", "Release"], ["inuse", "In use"]] as const;
type StepId = (typeof STEPS)[number][0];

const blankField = (): FieldDefinition => ({
  field_id: newFieldId(), name: "", description: "", data_type: "number", unit: null, extraction_instructions: "", required: false,
  source_doc_types: [], seed_keywords: [],
});

/** What a save registers: a field added by hand and left without a name is not part of it. */
const named = (s: DataPointSchema): DataPointSchema => ({ ...s, fields: s.fields.filter((f) => f.name.trim()) });

const READ_ONLY_TEXT = "The rule book schema is read-only; change rule_book.json and sign it.";

/** What the latest trial says before a release: it is running, failed, has warnings, or there was none. Never blocks. */
function TrialNote({ report, missing }: { report: CheckReport | undefined; missing: boolean }) {
  if (missing) return <p className="muted">No trial run for this version. You can still release.</p>;
  if (!report) return null;
  if (report.state === "running") return <p className="muted" role="status">Trial running on {report.companies.length} companies.</p>;
  if (report.state === "failed") return <p className="muted">The last trial failed. You can still release.</p>;
  const warnings = (report.fields ?? []).flatMap((f) => f.warnings.map((w) => `${f.name}: ${w}`));
  return warnings.length ? <ul className="defs-warnings" aria-label="Warnings from the last trial">{warnings.map((w) => <li key={w} className="defs-warn">{w}</li>)}</ul> : null;
}

/** The `Release schema` button of a draft: approvers get it behind a confirmation, analysts a note. */
function ReleaseStep({ schema, canRelease, busy, onRelease }: { schema: DataPointSchema; canRelease: boolean; busy: boolean; onRelease: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const report = useQuery({
    queryKey: ["schema-check-report", schema.schema_id, schema.version], queryFn: () => api.checkReport(schema.schema_id, schema.version ?? 1), retry: false,
    refetchInterval: (q) => (q.state.data?.state === "running" ? 10_000 : false), enabled: !schema.release_flag,
  });
  if (schema.release_flag) return <p className="muted">This version is released and never changes.</p>;
  return (
    <>
      <TrialNote report={report.data} missing={isNotFound(report.error)} />
      {canRelease
        ? <button type="button" disabled={busy} onClick={() => setConfirming(true)}>Release schema</button>
        : <p className="muted">Approvers release schemas.</p>}
      {confirming && (
        <ConfirmSignedIn
          title={`Release schema ${schema.schema_id}?`}
          confirmLabel="Release schema"
          onConfirm={() => { setConfirming(false); onRelease(); }}
          onCancel={() => setConfirming(false)}
        >
          <p>Releasing lets runs and extraction jobs use this version for final results. A released version never changes.</p>
        </ConfirmSignedIn>
      )}
    </>
  );
}

/** The ways to a new draft: from any version of this schema and, for a generated R&D Lab schema, from its taxonomy with the graph's terms. */
function StartStep({ versions, taxonomy, busy, onFrom, onFromTaxonomy }: {
  versions: number[]; taxonomy: boolean; busy: boolean; onFrom: (version: number) => void; onFromTaxonomy: () => void;
}) {
  return (
    <div className="defs-routes">
      {versions.map((v) => <button key={v} type="button" className="secondary" disabled={busy} onClick={() => onFrom(v)}>From v{v}</button>)}
      {taxonomy && <button type="button" className="secondary" disabled={busy} onClick={onFromTaxonomy}>From the ratified taxonomy with graph terms</button>}
    </div>
  );
}

export interface SchemaWorkbenchProps {
  schemaId: string;
  /** The version to show; the latest without it. */
  version?: number;
  /** A draft that is not registered yet (a schema drafted from text): it opens in `Edit`, saving registers it as v1. */
  unsaved?: DataPointSchema;
  /** The taxonomy version an R&D Lab schema was generated from; it adds the route that regenerates it with graph terms. */
  taxonomy?: { taxonomy_id: string; version: number };
  /** The stored file an unsaved draft from a document was made from: each field's sources link to it. */
  sourceFile?: { url: string; title: string };
  /** A line under the schema's name (the report of a draft from a document). */
  note?: ReactNode;
  /** Called after every save or release, with the schema that was saved or released. */
  onChange?: (saved: DataPointSchema) => void;
}

/** One schema's workbench: start a version, edit its fields, release it. Used by Definitions and next to a taxonomy. */
export function SchemaWorkbench({ schemaId, version, unsaved, taxonomy, sourceFile, note, onChange }: SchemaWorkbenchProps) {
  const me = useMe();
  const client = useQueryClient();
  const [viewing, setViewing] = useState<number | null>(version ?? null);
  const [step, setStep] = useState<StepId>("edit");
  const [draft, setDraft] = useState<DataPointSchema | null>(unsaved ?? null);
  const [base, setBase] = useState<number | undefined>(undefined);
  const [leftOut, setLeftOut] = useState<Set<string>>(new Set());
  const [fieldId, setFieldId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rules = useSchemaRules(draft, setDraft, busy);
  const suggestFor = useStableCallback((s: DataPointSchema) => void rules.suggest(s));
  useEffect(() => {
    if (unsaved) suggestFor(unsaved); // a new draft gets its rules suggested once
  }, [unsaved, suggestFor]);

  const latestQuery = useQuery({ queryKey: ["schema", schemaId, "latest"], queryFn: () => api.getSchema(schemaId), enabled: !unsaved });
  const latest = latestQuery.data;
  const other = latest && viewing !== null && viewing !== latest.version ? viewing : null;
  const otherQuery = useQuery({ queryKey: ["schema", schemaId, other], queryFn: () => api.getSchema(schemaId, other ?? undefined), enabled: other !== null });
  const schema = unsaved ?? (other === null ? latest : otherQuery.data);
  const before = (schema?.version ?? 1) - 1;
  const previous = useQuery({ queryKey: ["schema", schemaId, before], queryFn: () => api.getSchema(schemaId, before), enabled: !unsaved && before >= 1 }).data;

  if (!schema) {
    if (isNotFound(latestQuery.error)) return <p className="muted">No version of {schemaId} yet.</p>;
    const failure = latestQuery.error ?? otherQuery.error;
    return failure ? <p className="error-text" role="alert">{apiMessage(failure)}</p> : <p className="muted" role="status">Loading…</p>;
  }

  const readOnly = schema.schema_id === RULEBOOK_SCHEMA_ID;
  const canEdit = !!me && me.role !== "viewer" && !readOnly;
  const fields = (draft ?? schema).fields;
  const field = fields.find((f) => f.field_id === fieldId) ?? fields[0];
  const versions = Array.from({ length: latest?.version ?? 0 }, (_, i) => i + 1);

  async function run(work: () => Promise<DataPointSchema>, after?: (saved: DataPointSchema) => void) {
    setBusy(true);
    setError(null);
    try {
      const saved = await work();
      after?.(saved);
      await client.invalidateQueries({ queryKey: ["schema", schemaId] });
      await client.invalidateQueries({ queryKey: ["schema-overview"] });
      onChange?.(saved);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const openDraft = (from: DataPointSchema) => {
    setDraft(from);
    rules.reset();
    setBase(latest?.version);
    setLeftOut(new Set());
    setFieldId(from.fields[0]?.field_id ?? "");
    setStep("edit");
  };
  const openFrom = async (wanted: number) => {
    setBusy(true);
    setError(null);
    try {
      openDraft(wanted === schema.version ? schema : await api.getSchema(schemaId, wanted));
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const toggleTerm = (key: string) => setLeftOut((now) => { const next = new Set(now); if (!next.delete(key)) next.add(key); return next; });
  const afterSave = (saved: DataPointSchema) => { setDraft(null); setViewing(saved.version ?? null); };

  return (
    <div className="defs-bench">
      <header className="defs-bench-head">
        <strong>{`${schema.name} · schema v${schema.version} · ${schema.release_flag ? "released" : "draft"}`}</strong>
        {readOnly && <span className="defs-tag">Read-only</span>}
        <p className="mono muted">{schema.schema_id}</p>
        {note}
        {schema.release_flag && <p className="muted">Released by {schema.released_by} on {schema.released_at?.slice(0, 10)}</p>}
        {readOnly && <p className="muted">{READ_ONLY_TEXT}</p>}
      </header>
      <StepTabs label="Schema steps" active={step} onSelect={(id) => setStep(id as StepId)} tabs={STEPS.map(([id, label]) => ({ id, label }))} />
      {error && <p className="error-text" role="alert">{error}</p>}
      {step === "start" && !readOnly && canEdit && (
        <StartStep
          versions={versions}
          taxonomy={!!taxonomy}
          busy={busy}
          onFrom={(v) => void openFrom(v)}
          onFromTaxonomy={() => void run(() => api.generateTaxonomySchema(taxonomy!.taxonomy_id, taxonomy!.version, true), (saved) => { setViewing(saved.version ?? null); setStep("edit"); })}
        />
      )}
      {step === "start" && (readOnly || !canEdit) && <p className="muted">{readOnly ? READ_ONLY_TEXT : "Analysts and approvers start versions."}</p>}
      {step === "edit" && (
        <>
          <div className="toolbar">
            {canEdit && !draft && <button type="button" onClick={() => openDraft(schema)} disabled={busy || !field}>Edit fields</button>}
            {draft && canEdit && (
              <>
                <button type="button" disabled={busy || rules.waiting > 0 || !named(draft).fields.length} onClick={() => void run(() => api.registerSchema(prepareSave(named(draft), latest ?? null, leftOut), base), afterSave)}>
                  {rules.waiting > 0 ? `${rules.waiting} rule ${rules.waiting === 1 ? "suggestion" : "suggestions"} waiting` : "Save new draft version"}
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => {
                    const added = blankField();
                    setDraft({ ...draft, fields: [...draft.fields, added] });
                    setFieldId(added.field_id);
                  }}
                >
                  Add field
                </button>
                <button type="button" className="secondary" disabled={busy || !!unsaved} onClick={() => setDraft(null)}>Cancel</button>
              </>
            )}
            {unsaved && !canEdit && <p className="muted">Analysts and approvers save drafts.</p>}
          </div>
          <SchemaEditStep
            schema={schema} saved={!unsaved} previous={previous} fields={fields} fieldId={field?.field_id ?? ""} onField={setFieldId}
            editing={!!draft && canEdit} onFields={(next: FieldDefinition[]) => setDraft({ ...(draft ?? schema), fields: next })}
            leftOut={leftOut} onToggleTerm={toggleTerm} sourceFile={sourceFile}
            markers={rules.markers} onMarkerClick={rules.showRules}
          />
          {canEdit && rules.list}
        </>
      )}
      {step === "verify" && (unsaved
        ? <p className="muted">Save this draft as a version before a trial run.</p>
        : <SchemaVerifyStep key={`${schema.schema_id}:${schema.version}`} schema={schema} canRun={canEdit} />)}
      {step === "release" && (
        <ReleaseStep
          schema={schema}
          canRelease={me?.role === "approver" && !readOnly}
          busy={busy}
          onRelease={() => void run(() => api.releaseSchema(schema.schema_id, schema.version ?? 1), (saved) => setViewing(saved.version ?? null))}
        />
      )}
      {step === "inuse" && <SchemaInUseStep schemaId={schema.schema_id} />}
    </div>
  );
}
