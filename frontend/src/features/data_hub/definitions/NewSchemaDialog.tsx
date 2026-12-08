import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { Modal } from "../../../components/Modal";
import { apiMessage } from "../../../lib/apiError";
import type { DataPointSchema, SchemaOverviewRow } from "../../../types";
import { copySchema, newSchemaId } from "./schemaEdit";

type Route = "text" | "preset" | "copy";
const ROUTES: [Route, string][] = [["text", "From text"], ["preset", "From a preset"], ["copy", "Copy a schema"]];

/** `New schema`: a name and one of three routes. A preset or a copy is saved at once as v1; a draft from text is handed to
 * `onDrafted` and saved from the editor. */
export function NewSchemaDialog({ rows, onClose, onCreated, onDrafted }: {
  rows: SchemaOverviewRow[];
  onClose: () => void;
  onCreated: (schemaId: string) => void;
  onDrafted: (schema: DataPointSchema) => void;
}) {
  const [name, setName] = useState("");
  const [route, setRoute] = useState<Route>("text");
  const [text, setText] = useState("");
  const [presetId, setPresetId] = useState("");
  const [sourceId, setSourceId] = useState(rows[0]?.schema_id ?? "");
  const [sourceVersion, setSourceVersion] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.listPresets(), enabled: route === "preset" }).data ?? [];
  const id = newSchemaId(name);
  const source = rows.find((r) => r.schema_id === sourceId);
  const taken = rows.some((r) => r.schema_id === id);
  const ready = id !== "sch_" && !taken && (route === "text" ? !!text.trim() : route === "preset" ? !!presetId : !!source);

  async function create() {
    setBusy(true);
    setError(null);
    const label = name.trim();
    try {
      if (route === "text") {
        onDrafted({ ...(await api.draftSchema(text)), schema_id: id, name: label });
        return;
      }
      const from = route === "preset" ? await api.getPreset(presetId) : await api.getSchema(sourceId, sourceVersion ?? source?.latest_version);
      await api.registerSchema(copySchema(from, id, label));
      onCreated(id);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="New schema" onClose={onClose}>
      <form className="defs-new" onSubmit={(e) => { e.preventDefault(); if (ready && !busy) void create(); }}>
        <label className="field-label">
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </label>
        {taken && <p className="error-text" role="alert">A schema with id {id} exists. Choose another name.</p>}
        <div className="sub-nav" role="group" aria-label="How to start">
          {ROUTES.map(([value, label]) => <button key={value} type="button" aria-pressed={route === value} onClick={() => setRoute(value)}>{label}</button>)}
        </div>
        {route === "text" && (
          <label className="field-label">
            What should it find?
            <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
        )}
        {route === "preset" && (
          <label className="field-label">
            Preset
            <select value={presetId} onChange={(e) => setPresetId(e.target.value)}>
              <option value="" disabled>Choose a preset</option>
              {presets.map((p) => <option key={p.preset_id} value={p.preset_id}>{p.name}</option>)}
            </select>
          </label>
        )}
        {route === "copy" && (
          <div className="inline-fields">
            <label className="field-label">
              Schema
              <select value={sourceId} onChange={(e) => { setSourceId(e.target.value); setSourceVersion(null); }}>
                {rows.map((r) => <option key={r.schema_id} value={r.schema_id}>{r.name}</option>)}
              </select>
            </label>
            <label className="field-label">
              Version
              <select value={sourceVersion ?? source?.latest_version ?? 1} onChange={(e) => setSourceVersion(Number(e.target.value))}>
                {Array.from({ length: source?.latest_version ?? 1 }, (_, i) => i + 1).map((v) => <option key={v} value={v}>v{v}</option>)}
              </select>
            </label>
          </div>
        )}
        {error && <p className="error-text" role="alert">{error}</p>}
        <div className="toolbar">
          <button type="submit" disabled={!ready || busy}>{route === "text" ? "Draft schema" : "Create schema"}</button>
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  );
}
