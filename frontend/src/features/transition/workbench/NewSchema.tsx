import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { parseList } from "../../../lib/draftInput";
import { WORKBENCH, schemaPath } from "../../../lib/schemaAddress";
import type { DataPointSchema, SchemaDraftKind, SchemaDraftRow, SchemaOverviewRow } from "../../../types";
import { copySchema, newSchemaId } from "../../data_hub/definitions/schemaEdit";
import { LibraryPicker } from "./LibraryPicker";
import { ReadyMade } from "./ReadyMade";
import { NO_ACTIVITY, NOTHING_PICKED, type Activity, type Picked, type StartWith, type Way } from "./schemaStart";
import { activitySchema, describeSchema, indicatorSchema, readyMadeSchema, readyValuesQuery, useVersions } from "./queries";
import { keepOrigin } from "./tables";
import type { Arrival } from "./place";
import { WideSplit } from "./WideSplit";
import { Icon } from "../../../components/Icon";
import { readFirst } from "../../../lib/storing";

const WAYS: [Way, string, string][] = [
  ["describe", "Describe it", "ARP writes the fields from your own words."],
  ["upload", "Upload a document", "ARP reads a standard or policy and writes the fields."],
  ["library", "Reference Library", "Pick indicators or a taxonomy activity."],
  ["ready", "Ready-made values", "How a company is involved in one activity."],
  ["copy", "Copy a schema", "Start from one you have."],
];
const WRITTEN = "ARP fills what the template asks for. What your text leaves open is marked as missing.";
const AT_ONCE = "The draft opens at once. What the template still asks for is marked as missing.";

/** `New schema`: a name and one of five ways to start. A copy or a pick from the library is saved as v1 and opened; a description or a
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
  const [activity, setActivity] = useState<Activity>(NO_ACTIVITY);
  const [source, setSource] = useState<Source>({ schemaId: schemas[0]?.schema_id ?? "", version: null });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const typed = !busy && (typedName !== (start?.name ?? null) || text !== (start?.text ?? "") || !!file || !!focus || !!picked.keys.length || picked.activity !== null || !!activity.name || !!activity.words || !!activity.keys);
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

  /** The chosen values of the activity as fields; without a choice the recommended ones. */
  async function readyFields(): Promise<DataPointSchema> {
    const values = (await client.fetchQuery(readyValuesQuery)).flatMap((g) => g.values);
    const keys = activity.keys ?? values.filter((v) => v.recommended).map((v) => v.key);
    return readyMadeSchema({ name, activity: activity.name, words: parseList(activity.words), keys });
  }

  /** Starts the draft ARP writes in the background and answers its address. */
  async function startDraft(): Promise<string> {
    const draft = way === "describe"
      ? await describeSchema({ name, text })
      : await api.startSchemaDraft({ file: file!, name, kind, focus: focus.trim() || undefined });
    void client.invalidateQueries({ queryKey: ["schema-drafts"] });
    return keepOrigin(`${WORKBENCH}/new`, search, { draft: draft.draft_id });
  }

  /** The picked or copied fields as a schema that is not saved yet. */
  async function filledSchema(): Promise<DataPointSchema> {
    if (way === "copy") return copySchema(await api.getSchema(source.schemaId, source.version ?? undefined), id, name);
    if (way === "ready") return readyFields();
    if (picked.activity !== null) return copySchema(await client.fetchQuery(activitySchema(picked.activity)), id, name);
    return indicatorSchema({ name, indicator_keys: picked.keys });
  }

  /** Saves the picked or copied fields as v1 and answers the schema's address. */
  async function saveFilled(): Promise<string> {
    await api.registerSchema(await readFirst(filledSchema), 0);
    void client.invalidateQueries({ queryKey: ["schema-overview"] });
    return keepOrigin(schemaPath(id), search);
  }

  async function create() {
    const problem = missing();
    setError(problem);
    if (problem || taken || busy) return;
    setBusy(true);
    try {
      void navigate(await (writtenByArp ? startDraft() : saveFilled()), { state: { made: true } satisfies Arrival });
    } catch (err) {
      setError(apiMessage(err));
      setBusy(false);
    }
  }

  return (
    <WideSplit label="New schema" next={writtenByArp ? WRITTEN : AT_ONCE} step={busy}>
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
        {way === "ready" && <ReadyMade activity={activity} onActivity={setActivity} />}
        {way === "copy" && <SourceFields schemas={schemas} source={source} onSource={setSource} />}
        <div className="toolbar">
          {error && <p className="error-text" role="alert">{error}</p>}
          <button type="submit" disabled={busy} aria-busy={busy}><Icon name="Add" />Create draft</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => void navigate(WORKBENCH)}>Cancel</button>
        </div>
      </form>
    </WideSplit>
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
