import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import type { DataPointSchema, SchemaDraftKind, SchemaDraftRow, SchemaOverviewRow } from "../../../types";
import { copySchema, newSchemaId } from "../../data_hub/definitions/schemaEdit";
import { LibraryPicker } from "./LibraryPicker";
import { NOTHING_PICKED, type Picked, type StartWith, type Way } from "./schemaStart";
import { activitySchema, describeSchema, indicatorSchema, useVersions } from "./queries";
import { HOME, keepOrigin, MADE, schemaPath } from "./tables";
import { useKeepFocus } from "./useKeepFocus";

const WAYS: [Way, string, string][] = [
  ["describe", "Describe it", "ARP writes the fields from your own words."],
  ["upload", "Upload a document", "ARP reads a standard or policy and writes the fields."],
  ["library", "Reference Library", "Pick indicators or a taxonomy activity."],
  ["copy", "Copy a schema", "Start from one you have."],
];
const WRITTEN = "ARP writes the fields with type, unit, instructions and keywords. You read and change them before anything is used.";
const AT_ONCE = "The draft opens at once with all fields filled in.";

/** `New schema`: a name and one of four ways to start. A copy or a pick from the library is saved as v1 and opened; a description or a
 * document starts a draft that ARP writes in the background. `onTyped` hears whether the form holds input that leaving would lose. */
export function NewSchema({ schemas, drafts, themeName, onTyped }: {
  schemas: SchemaOverviewRow[]; drafts: SchemaDraftRow[]; themeName: string | null; onTyped: (typed: boolean) => void;
}) {
  const { search, state } = useLocation();
  const [start] = useState(state as StartWith | null); // an address that is put back comes without it
  const client = useQueryClient();
  const navigate = useNavigate();

  const [way, setWay] = useState<Way>(start?.way ?? "describe");
  const [typedName, setName] = useState<string | null>(start?.name ?? null);
  const [text, setText] = useState(start?.text ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState<SchemaDraftKind>("disclosures");
  const [focus, setFocus] = useState("");
  const [picked, setPicked] = useState<Picked>(NOTHING_PICKED);
  const [source, setSource] = useState<Source>({ schemaId: schemas[0]?.schema_id ?? "", version: null });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pane = useKeepFocus(busy);

  const typed = !busy && (typedName !== (start?.name ?? null) || text !== (start?.text ?? "") || !!file || !!focus || !!picked.keys.length || picked.activity !== null);
  useEffect(() => {
    onTyped(typed);
    return () => onTyped(false);
  }, [typed, onTyped]);

  const shownName = typedName ?? themeName ?? "";
  const name = shownName.trim();
  const writtenByArp = way === "describe" || way === "upload";
  const id = newSchemaId(name);
  const taken = schemas.some((s) => s.schema_id === id) || drafts.some((d) => d.schema_id === id && d.status !== "failed");

  /** What is still missing, or null. */
  function missing(): string | null {
    if (id === "sch_") return "Give the schema a name.";
    if (way === "describe" && !text.trim()) return "Describe what you want to know.";
    if (way === "upload" && !file) return "Choose a document.";
    if (way === "library" && !picked.keys.length && picked.activity === null) return "Pick at least one indicator, or one activity.";
    return null;
  }

  /** Starts the draft ARP writes in the background and answers its address. */
  async function startDraft(): Promise<string> {
    const framework_id = start?.frameworkId ?? undefined;
    const draft = way === "describe"
      ? await describeSchema({ name, text, framework_id })
      : await api.startSchemaDraft({ file: file!, name, kind, focus: focus.trim() || undefined, framework_id });
    void client.invalidateQueries({ queryKey: ["schema-drafts"] });
    return keepOrigin(`${HOME}/new`, search, { draft: draft.draft_id });
  }

  /** The picked or copied fields as a schema that is not saved yet. */
  async function filledSchema(): Promise<DataPointSchema> {
    if (way === "copy") return copySchema(await api.getSchema(source.schemaId, source.version ?? undefined), id, name);
    if (picked.activity !== null) return copySchema(await client.fetchQuery(activitySchema(picked.activity)), id, name);
    return indicatorSchema({ name, indicator_keys: picked.keys });
  }

  /** Saves the picked or copied fields as v1 and answers the schema's address. */
  async function saveFilled(): Promise<string> {
    await api.registerSchema(await filledSchema(), 0);
    void client.invalidateQueries({ queryKey: ["schema-overview"] });
    return keepOrigin(schemaPath(id), search);
  }

  async function create() {
    const problem = missing();
    setError(problem);
    if (problem || taken || busy) return;
    setBusy(true);
    try {
      void navigate(await (writtenByArp ? startDraft() : saveFilled()), { state: MADE });
    } catch (err) {
      setError(apiMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="swb-split swb-split-wide">
      <section className="swb-left" aria-label="New schema" ref={pane} tabIndex={-1}>
        <h2>New schema</h2>
        <p className="swb-line">Choose how to start. The result is always a draft that you can read and change.</p>
        <form className="swb-form" noValidate inert={busy} onSubmit={(e) => { e.preventDefault(); void create(); }}>
          <fieldset className="swb-ways">
            <legend className="visually-hidden">How to start</legend>
            {WAYS.map(([value, title, what]) => (
              <label key={value} data-chosen={way === value || undefined}>
                <input type="radio" name="way" aria-label={title} aria-description={what} checked={way === value} onChange={() => { setWay(value); setError(null); }} /> <strong>{title}</strong> <span>{what}</span>
              </label>
            ))}
          </fieldset>
          <div>
            <label><span className="swb-label">Schema name</span><input type="text" value={shownName} onChange={(e) => setName(e.target.value)} /></label>
            {taken && <span className="error-text" role="alert">A schema with id {id} exists. Choose another name.</span>}
          </div>
          {way === "describe" && (
            <label><span className="swb-label">What do you want to know from the reports?</span>
              <textarea rows={5} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} /></label>
          )}
          {way === "upload" && (
            <>
              <div>
                <span className="swb-label">Document</span>
                <label className="swb-file">
                  {file && <span>{file.name}</span>}
                  <input className="visually-hidden" type="file" aria-label="Document" accept=".pdf,.docx,.html,.htm" onChange={(e) => setFile(e.target.files?.[0] ?? file)} />
                  <span className="swb-file-button">{file ? "Choose another file" : "Choose a file"}</span>
                </label>
              </div>
              <div className="swb-form-pair">
                <label><span className="swb-label">Kind of document</span>
                  <select value={kind} onChange={(e) => setKind(e.target.value as SchemaDraftKind)}>
                    <option value="disclosures">Regulation or standard</option>
                    <option value="criteria">Technical criteria</option>
                  </select></label>
                <label><span className="swb-label">Focus (optional)</span>
                  <input type="text" maxLength={500} placeholder="Only the disclosure requirements" value={focus} onChange={(e) => setFocus(e.target.value)} /></label>
              </div>
              <p className="muted">PDF, Word or HTML. Use standards you may share, such as EU law, TPT or TNFD. ISO texts are not licensed.</p>
            </>
          )}
          {way === "library" && <LibraryPicker picked={picked} onPicked={setPicked} />}
          {way === "copy" && <SourceFields schemas={schemas} source={source} onSource={setSource} />}
          <div className="toolbar">
            {error && <p className="error-text" role="alert">{error}</p>}
            <button type="submit" disabled={busy}>Create draft</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void navigate(HOME)}>Cancel</button>
          </div>
        </form>
      </section>
      <section className="swb-right"><h2>What happens next</h2><p className="muted">{writtenByArp ? WRITTEN : AT_ONCE}</p></section>
    </div>
  );
}

interface Source { schemaId: string; version: number | null }

/** `Schema to copy` and its `Version`; without a chosen one the latest. */
function SourceFields({ schemas, source, onSource }: { schemas: SchemaOverviewRow[]; source: Source; onSource: (source: Source) => void }) {
  const versions = useVersions(source.schemaId).data ?? [];
  const chosen = versions.find((v) => v.version === source.version) ?? versions[0];
  return (
    <>
      <div className="swb-form-pair">
        <label><span className="swb-label">Schema to copy</span>
          <select value={source.schemaId} onChange={(e) => onSource({ schemaId: e.target.value, version: null })}>
            {schemas.map((s) => <option key={s.schema_id} value={s.schema_id}>{s.name}</option>)}
          </select></label>
        <label><span className="swb-label">Version</span>
          <select value={chosen?.version ?? ""} onChange={(e) => onSource({ ...source, version: Number(e.target.value) })}>
            {versions.map((v) => <option key={v.version} value={v.version}>v{v.version}, {v.state}</option>)}
          </select></label>
      </div>
      <p className="muted" role="status">{chosen && `${chosen.field_count === 1 ? "The 1 field is" : `All ${chosen.field_count} fields are`} copied. The original stays as it is.`}</p>
    </>
  );
}
