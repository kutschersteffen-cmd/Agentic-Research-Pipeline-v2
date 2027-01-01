import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EmptyCard } from "../../../components/EmptyCard";
import { ProposedTag } from "../../../components/ProposedTag";
import { LoadError } from "../../../components/LoadError";
import { Select } from "../../../components/ui/Select";
import { Modal } from "../../../components/ui/Modal";
import { activatable } from "../../../lib/activatable";
import { whenStepEnds, calcApi, calcHref, calcKeys, calcListQuery, type CalculationLine } from "../../../lib/argusCalculations";
import { errorDetail } from "../../../lib/barrier";
import { when } from "../../../lib/runs";
import type { Project } from "../../../types";
import { useCanEdit } from "../projects/useCanEdit";
import { AddField } from "./AddField";
import { canBeCalculated, useProjectFields } from "./useProjectFields";

/** What is left to do for the year: values to check, else values that wait for a review, else companies without inputs. */
function Open({ line }: { line: CalculationLine }) {
  const { check, waiting, missing } = line.counts;
  if (check) return <span className="calc-state" data-marker="waiting">{check} to check</span>;
  if (waiting) return <span className="calc-state" data-marker="waiting">{waiting} wait for review</span>;
  if (missing) return <span className="calc-state" data-marker="none">{missing} without inputs</span>;
  return <span className="muted">None</span>;
}

/** `New calculation`: a result field that is a number or a text without a calculation, or a field of its own. */
function NewCalculation({ project, taken, onClose }: { project: Project; taken: Set<string>; onClose: () => void }) {
  const { fields, ready } = useProjectFields(project);
  const queryClient = useQueryClient();
  const options = fields.filter(({ field }) => canBeCalculated(field) && !taken.has(field.field_id));
  const [choice, setChoice] = useState("");
  const [adding, setAdding] = useState(false);
  const create = useMutation({
    mutationFn: (pick: { fieldId: string; addonId: string | null }) => calcApi.create(project.project_id, pick.fieldId, pick.addonId),
    onSuccess: (made) => {
      void queryClient.invalidateQueries({ queryKey: calcKeys.all(project.project_id) });
      window.location.hash = calcHref(project.project_id, made.calculation_id);
    },
  });
  const picked = options.find(({ field }) => field.field_id === choice);
  return (
    <>
      <Modal title="New calculation" compact onClose={onClose} foot={(
        <>
          <button type="button" className="secondary" onClick={() => setAdding(true)}>Add a field</button>
          <button type="button" disabled={!picked || create.isPending} aria-busy={create.isPending} onClick={() => picked && create.mutate({ fieldId: picked.field.field_id, addonId: picked.addonId })}>Create</button>
        </>
      )}>
        <div className="calc-form">
          <label className="field-label">The field the calculation fills
            <Select value={choice} disabled={!ready || options.length === 0}
              options={[{ value: "", label: options.length || !ready ? "Choose a field" : "No field is left", disabled: true }, ...options.map(({ field, addonId, schemaName }) => ({ value: field.field_id, label: field.name, group: addonId ? schemaName : undefined }))]}
              onChange={setChoice} />
          </label>
          <p className="muted">Any field but a date that nothing calculates yet. A field that is not in the schema can be added.</p>
          {create.isError && <p className="error-text" role="alert">{errorDetail(create.error)}</p>}
        </div>
      </Modal>
      {adding && <AddField project={project} onClose={() => setAdding(false)} onAdded={(fieldId, addonId) => { setAdding(false); create.mutate({ fieldId, addonId }); }} />}
    </>
  );
}

/** `#/argus/projects/<id>/calculations`: the calculations of the project and how many companies each one covers. */
export function CalculationList({ project }: { project: Project }) {
  const id = project.project_id;
  const canEdit = useCanEdit();
  const queryClient = useQueryClient();
  const list = useQuery({ ...calcListQuery(id), refetchInterval: (q) => (q.state.data?.running ? 2000 : false) });
  const [making, setMaking] = useState(false);
  const run = useMutation({ mutationFn: () => calcApi.run(id), onSuccess: () => { void queryClient.invalidateQueries({ queryKey: calcKeys.all(id) }); whenStepEnds(queryClient, id); } });
  const companies = project.universe.length;
  const lines = list.data?.calculations ?? [];
  return (
    <div className="aprj-body calc">
      <div className="page-sub">
        <div>
          <p className="page-what">Run after the extraction and again whenever an input changes. No model is used.</p>
          {list.data && <p className="muted" role="status">{list.data.running ? "Calculating…" : list.data.last_run_at ? `Last step ${when(list.data.last_run_at)}` : "No step has run yet."}</p>}
        </div>
        {canEdit && (
          <div className="scr-actions">
            <button type="button" className="secondary" disabled={run.isPending || list.data?.running} aria-busy={run.isPending || list.data?.running} onClick={() => run.mutate()}>Run calculations</button>
            <button type="button" onClick={() => setMaking(true)}>New calculation</button>
          </div>
        )}
      </div>
      {run.isError && <p className="error-text" role="alert">{errorDetail(run.error)}</p>}
      {list.isError && <LoadError what="The calculations" error={list.error} />}
      {list.isSuccess && lines.length === 0 && <EmptyCard title="No calculations yet" text="A calculation fills a field from the values the extraction read, for example a share from two amounts." />}
      {lines.length > 0 && (
        <div className="wb-scroll" role="region" aria-label="Calculations" tabIndex={0}>
          <table className="plain-table phone-rows">
            <thead><tr><th scope="col">Calculated value</th><th scope="col" className="calc-num">Calculated</th><th scope="col">Open</th><th scope="col">Version</th></tr></thead>
            <tbody>
              {lines.map((l) => (
                <tr key={l.calculation_id} {...activatable(() => { window.location.hash = calcHref(id, l.calculation_id, undefined, list.data?.year); })}>
                  <td><a href={calcHref(id, l.calculation_id, undefined, list.data?.year)} onClick={(e) => e.stopPropagation()}>{l.name}</a></td>
                  <td data-label="Calculated" className="calc-num">{l.counts.calculated} of {companies}</td>
                  <td data-label="Open"><Open line={l} /></td>
                  <td data-label="Version">{l.has_draft ? `Draft of version ${(l.released_version ?? 0) + 1}` : l.released_version ? `Released, version ${l.released_version}` : "Draft"}{l.has_suggestion && <> <ProposedTag>Proposed</ProposedTag></>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {making && <NewCalculation project={project} taken={new Set(lines.map((l) => l.field_id))} onClose={() => setMaking(false)} />}
    </div>
  );
}
