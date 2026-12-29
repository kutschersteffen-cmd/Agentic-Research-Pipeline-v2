import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Modal } from "../../../components/ui/Modal";
import { Select } from "../../../components/ui/Select";
import { calcApi, type NewSchemaField } from "../../../lib/argusCalculations";
import { projectKeys } from "../../../lib/argusProjects";
import { errorDetail } from "../../../lib/barrier";
import type { Project } from "../../../types";

const TYPES = [
  { value: "number", label: "Number" }, { value: "amount", label: "Amount" }, { value: "percentage", label: "Percentage" }, { value: "text", label: "Text" },
] as const;

/** `Add a field`: a field in the next released version of the project's own schema (or an add-on's). The extraction reads it from the next
 * run on, and only what is printed. `name` starts the dialog with the name a formula asked for. */
export function AddField({ project, name: asked = "", onAdded, onClose }: { project: Project; name?: string; onAdded: (fieldId: string, addonId: string | null) => void; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(asked);
  const [type, setType] = useState<NewSchemaField["data_type"]>("number");
  const [unit, setUnit] = useState("");
  const [description, setDescription] = useState("");
  const [addon, setAddon] = useState("");
  const add = useMutation({
    mutationFn: () => calcApi.addField(project.project_id, { name: name.trim(), data_type: type, unit: unit.trim() || null, description: description.trim(), addon_id: addon || null }),
    onSuccess: (added) => {
      void queryClient.invalidateQueries({ queryKey: projectKeys.one(project.project_id), exact: true });
      onAdded(added.field_id, addon || null);
    },
  });
  const ready = name.trim() !== "" && description.trim() !== "";
  return (
    <Modal title="Add a field" compact onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        <button type="submit" form="calc-add-field" disabled={!ready || add.isPending} aria-busy={add.isPending}>Add the field</button>
      </>
    )}>
      <form id="calc-add-field" className="calc-form" onSubmit={(e) => { e.preventDefault(); if (ready && !add.isPending) add.mutate(); }}>
        <label className="field-label">Name<input value={name} maxLength={120} autoFocus={!asked} onChange={(e) => setName(e.target.value)} /></label>
        <div className="calc-row">
          <label className="field-label">Type<Select value={type} options={[...TYPES]} onChange={setType} /></label>
          <label className="field-label">Unit<input value={unit} maxLength={40} placeholder={type === "percentage" ? "%" : "MWh"} onChange={(e) => setUnit(e.target.value)} /></label>
        </div>
        <label className="field-label">Description for the model
          <textarea rows={3} value={description} maxLength={2000} autoFocus={!!asked} placeholder="What the field means, as the report words it" onChange={(e) => setDescription(e.target.value)} />
        </label>
        {(project.addons?.length ?? 0) > 0 && (
          <label className="field-label">Schema
            <Select value={addon} options={[{ value: "", label: "Main schema" }, ...(project.addons ?? []).map((a) => ({ value: a.addon_id, label: a.label }))]} onChange={setAddon} />
          </label>
        )}
        <p className="muted">The extraction reads the field from the next run on, and only what is printed. It joins the schema as its next version.</p>
        {add.isError && <p className="error-text" role="alert">{errorDetail(add.error)}</p>}
      </form>
    </Modal>
  );
}
