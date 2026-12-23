import { useMemo } from "react";
import { FileLink } from "../../../components/FileLink";
import { SchemaFieldsEditor } from "../../../components/SchemaFieldsEditor";
import { useContextSelection, useShowPanel } from "../../../lib/contextPanel";
import type { DataPointSchema, FieldDefinition } from "../../../types";
import { PreviewHitsButton } from "./PreviewHitsButton";
import { fieldTags, schemaChanges, searchTerms, termKey } from "./schemaEdit";

/** The search terms a field took from the theme graph: while editing, a click leaves one out (or takes it back). */
function GraphTerms({ field, editing, leftOut, onToggle }: { field: FieldDefinition; editing: boolean; leftOut: Set<string>; onToggle: (key: string) => void }) {
  const terms = field.graph_keywords ?? [];
  if (!terms.length) return null;
  return (
    <div className="defs-terms" aria-label="Search terms from the graph">
      {terms.map((term) => {
        const key = termKey(field.field_id, term);
        const out = leftOut.has(key);
        const label = <>{term} <small>from graph</small></>;
        return editing
          ? <button key={term} type="button" className="chip defs-term secondary" aria-pressed={!out} data-left-out={out} onClick={() => onToggle(key)}>{label}</button>
          : <span key={term} className="chip defs-term">{label}</span>;
      })}
    </div>
  );
}

/** Where in the standard a drafted field comes from: one line per quote, and the stored file when the draft is open. */
function FieldSources({ field, sourceFile }: { field: FieldDefinition; sourceFile?: { url: string; title: string } }) {
  const sources = field.source_refs ?? [];
  if (!sources.length) return null;
  return (
    <section className="defs-sources" aria-label="Sources">
      <h4>Sources</h4>
      <ul>{sources.map((s, i) => <li key={i}>{`${s.page != null ? `p. ${s.page}: ` : ""}"${s.quote}"`}</li>)}</ul>
      {sourceFile && <FileLink url={sourceFile.url} name={sourceFile.title} open>Open document</FileLink>}
    </section>
  );
}

/** The selected field in the context panel (spec research-workbench, slice 9): its instruction. The schema has no "where to look"
 * or "search terms" of its own yet, so those two read "—". */
function useFieldSelection(schema: DataPointSchema, field: FieldDefinition | undefined) {
  const selection = useMemo(() => field && {
    title: field.name,
    detail: `${schema.name} · v${schema.version}`,
    tabs: {},
    panes: [{
      id: "field",
      label: "Field",
      content: (
        <dl className="defs-panel-field">
          <dt>Instruction</dt><dd>{field.extraction_instructions || "—"}</dd>
          <dt>Where to look</dt><dd>—</dd>
          <dt>Search terms</dt><dd>—</dd>
        </dl>
      ),
    }],
  }, [schema.name, schema.version, field]);
  useContextSelection(selection ?? null);
}

function FieldDetails({ field }: { field: FieldDefinition }) {
  return (
    <>
      <p>{field.description}</p>
      <dl>
        <dt>Type and unit</dt><dd>{field.data_type}{field.unit ? ` · ${field.unit}` : ""}</dd>
        <dt>Extraction instructions</dt><dd>{field.extraction_instructions || "—"}</dd>
        <dt>Seed keywords</dt><dd>{field.seed_keywords.join(", ") || "—"}</dd>
        <dt>Excluded keywords</dt><dd>{field.exclusion_keywords?.join(", ") || "—"}</dd>
        <dt>Document types</dt><dd>{(field.document_routing?.doc_types ?? field.source_doc_types).join(", ") || "All available types"}</dd>
        <dt>Section headings</dt><dd>{field.document_routing?.sections?.join(", ") || "All sections"}</dd>
        {field.document_routing && (
          <><dt>Source fallback</dt><dd>{field.document_routing.fallback ? "Broaden to available sources" : "Keep the preferred scope"}</dd></>
        )}
      </dl>
    </>
  );
}

/** What a version changed against the one before it: one line per added, removed or changed field. */
function Changes({ previous, schema }: { previous: DataPointSchema; schema: DataPointSchema }) {
  const { added, removed, changed } = schemaChanges(previous, schema);
  return (
    <section className="defs-changes" aria-label={`Changes vs v${previous.version}`}>
      <h3>Changes vs v{previous.version}</h3>
      {added.length + removed.length + changed.length === 0 && <p className="muted">No field changed.</p>}
      <ul>
        {added.map((f) => <li key={`+${f.field_id}`}>Added <strong>{f.name}</strong></li>)}
        {removed.map((f) => <li key={`-${f.field_id}`}>Removed <strong>{f.name}</strong></li>)}
        {changed.map(({ field, attributes }) => <li key={`~${field.field_id}`}>Changed <strong>{field.name}</strong>: {attributes.join(", ")}</li>)}
      </ul>
    </section>
  );
}

/** The `Edit` step: the field list (each field tagged new or changed against the previous version), the selected field and
 * what the version changed. `fields` are the draft's while editing, else the shown version's. */
export function SchemaEditStep({ schema, saved, previous, fields, fieldId, onField, editing, onFields, leftOut, onToggleTerm, sourceFile, markers, onMarkerClick }: {
  schema: DataPointSchema;
  /** False for a draft that is not registered yet: it has no trial sample to preview against. */
  saved: boolean;
  previous: DataPointSchema | undefined;
  fields: FieldDefinition[];
  fieldId: string;
  onField: (id: string) => void;
  editing: boolean;
  onFields: (fields: FieldDefinition[]) => void;
  leftOut: Set<string>;
  onToggleTerm: (key: string) => void;
  /** The stored file of a draft from a document, for the `Open document` link of each field's sources. */
  sourceFile?: { url: string; title: string };
  /** While editing: how many rules a field has, by field id; a click goes to them. */
  markers?: Record<string, string>;
  onMarkerClick?: (fieldId: string) => void;
}) {
  const tags = previous && schema.version !== 1 ? fieldTags(schemaChanges(previous, schema)) : new Map<string, "new" | "changed">();
  const field = fields.find((f) => f.field_id === fieldId) ?? fields[0];
  useFieldSelection(schema, field);
  const showField = useShowPanel(); // below 1101 px the panel is closed until a field is picked
  return (
    <>
      <ul className="defs-fields" aria-label="Fields">
        {fields.map((f) => (
          <li key={f.field_id}>
            <button type="button" className="defs-field" aria-current={f === field} onClick={() => { onField(f.field_id); showField(); }}>
              <span>
                {f.name || <em>New field</em>}
                {tags.get(f.field_id) && <span className={`defs-tag defs-tag-${tags.get(f.field_id)}`}>{tags.get(f.field_id)}</span>}
              </span>
              <code>{f.field_id}</code>
              <span className="muted">{f.data_type}</span>
            </button>
          </li>
        ))}
      </ul>
      {previous && schema.version !== 1 && <Changes previous={previous} schema={schema} />}
      {field && (
        <section className="defs-field-body" aria-label={`Field ${field.name}`}>
          <h3>{editing ? "Edit field" : field.name} <code>{field.field_id}</code></h3>
          <FieldSources field={field} sourceFile={sourceFile} />
          {editing && <p className="muted">Underlined fields can be changed. Plain text is a label.</p>}
          {editing
            ? <SchemaFieldsEditor fields={[field]} markers={markers} onMarkerClick={onMarkerClick} onChange={([edited]) => onFields(fields.map((f) => (f.field_id === edited.field_id ? edited : f)))} />
            : <FieldDetails field={field} />}
          <GraphTerms field={field} editing={editing} leftOut={leftOut} onToggle={onToggleTerm} />
          <PreviewHitsButton
            key={`${schema.schema_id}:${schema.version}:${field.field_id}`}
            schemaId={schema.schema_id}
            version={saved ? schema.version : undefined}
            keywords={searchTerms(field, leftOut)}
            exclude={field.exclusion_keywords}
            docTypes={(field.document_routing?.doc_types?.length ? field.document_routing.doc_types : field.source_doc_types).map(String)}
          />
        </section>
      )}
    </>
  );
}
