import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { Modal } from "../../../components/Modal";
import { apiMessage } from "../../../lib/apiError";
import type { DataPointSchema, SchemaDraftKind, SchemaOverviewRow } from "../../../types";
import { DraftProgress } from "./SchemaDrafts";
import { copySchema, newSchemaId } from "./schemaEdit";

type Route = "text" | "document" | "preset" | "copy";
const ROUTES: [Route, string][] = [["text", "From text"], ["document", "From a document"], ["preset", "From a preset"], ["copy", "Copy a schema"]];
const KINDS: [SchemaDraftKind, string][] = [["criteria", "Technical criteria"], ["disclosures", "Disclosure requirements"]];

/** `New schema`: a name and one of four routes. A preset or a copy is saved at once as v1; a draft from text is handed to
 * `onDrafted` and saved from the editor; a document starts a draft in the background (`onDocumentStarted`) and, once it is
 * ready while the dialog is open, `onDocumentReady` opens it in the editor. */
export function NewSchemaDialog({ rows, onClose, onCreated, onDrafted, onDocumentStarted, onDocumentReady }: {
  rows: SchemaOverviewRow[];
  onClose: () => void;
  onCreated: (schemaId: string) => void;
  onDrafted: (schema: DataPointSchema) => void;
  onDocumentStarted: () => void;
  onDocumentReady: (draftId: string) => void;
}) {
  const [name, setName] = useState("");
  const [route, setRoute] = useState<Route>("text");
  const [text, setText] = useState("");
  const [presetId, setPresetId] = useState("");
  const [sourceId, setSourceId] = useState(rows[0]?.schema_id ?? "");
  const [sourceVersion, setSourceVersion] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState<SchemaDraftKind>("disclosures");
  const [focus, setFocus] = useState("");
  const [started, setStarted] = useState<{ draftId: string; title: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.listPresets(), enabled: route === "preset" }).data ?? [];
  const id = newSchemaId(name);
  const source = rows.find((r) => r.schema_id === sourceId);
  const taken = rows.some((r) => r.schema_id === id);
  const needs = { text: !!text.trim(), document: !!file, preset: !!presetId, copy: !!source }[route];
  const ready = id !== "sch_" && !taken && needs;

  async function create() {
    setBusy(true);
    setError(null);
    const label = name.trim();
    try {
      if (route === "document") {
        const draft = await api.startSchemaDraft({ file: file!, name: label, kind, focus: focus.trim() || undefined });
        setStarted({ draftId: draft.draft_id, title: file!.name.replace(/\.[^.]+$/, "") });
        onDocumentStarted();
        return;
      }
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

  if (started) {
    return (
      <Modal title="New schema" onClose={onClose}>
        <DraftProgress draftId={started.draftId} title={started.title} onReady={onDocumentReady} onClose={onClose} />
      </Modal>
    );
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
        {route === "document" && (
          <>
            <label className="field-label">
              File
              <input type="file" accept=".pdf,.docx,.html,.htm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </label>
            <div className="inline-fields">
              <label className="field-label">
                Kind
                <select value={kind} onChange={(e) => setKind(e.target.value as SchemaDraftKind)}>
                  {KINDS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
              <label className="field-label">
                Focus (optional)
                <input value={focus} maxLength={500} onChange={(e) => setFocus(e.target.value)} />
              </label>
            </div>
            <p className="muted">Use standards you may share, such as EU law, TPT or TNFD. ISO texts are not licensed.</p>
          </>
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
          <button type="submit" disabled={!ready || busy}>{route === "text" ? "Draft schema" : route === "document" ? "Draft" : "Create schema"}</button>
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  );
}
