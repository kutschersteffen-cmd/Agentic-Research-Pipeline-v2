import { addedTo } from "../../../lib/addedTo";
import type { ReactNode } from "react";
import type { FieldDefinition } from "../../../types";
import { docTypesOf, docTypesText, formOf, TYPE_NAMES } from "./fieldForm";
import { settingsEntries } from "./fieldSettings";

/** One line of a details list: what it is, and its content. */
export function Entry({ label, wide = false, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return <div className={wide ? "swb-wide" : undefined}><dt>{label}</dt><dd>{children}</dd></div>;
}

const Keywords = ({ words }: { words: string[] }) =>
  words.length ? <ul className="swb-words">{words.map((w) => <li key={w} className="swb-word">{w}</li>)}</ul> : <>—</>;

/** Everything a person reads about one field of `fields`. */
export function FieldDetails({ field, fields }: { field: FieldDefinition; fields: FieldDefinition[] }) {
  const sources = field.source_refs ?? [];
  const settings = settingsEntries(formOf(field), fields);
  return (
    <>
      <dl className="swb-details">
        <Entry label="Type">{TYPE_NAMES[field.data_type]}</Entry>
        <Entry label="Unit">{field.unit || "—"}</Entry>
        {!field.derived_rule && <Entry label="Document type">{docTypesText(docTypesOf(field), field.document_routing ? ", then " : ", ")}</Entry>}
        <Entry label="Technical id"><code>{field.field_id}</code></Entry>
        {field.data_type === "enum" && <Entry label="Choices" wide><Keywords words={field.allowed_values ?? []} /></Entry>}
        <Entry label="What it asks" wide>{field.description || "—"}</Entry>
        {addedTo(field.description, field.extraction_instructions) && <Entry label="Extraction instructions" wide>{addedTo(field.description, field.extraction_instructions)}</Entry>}
        {([["Seed keywords", field.seed_keywords], ["Excluded keywords", field.exclusion_keywords], ["Section headings", field.document_routing?.sections]] as const).map(([label, words]) => words?.length ? <Entry key={label} label={label} wide><Keywords words={words} /></Entry> : null)}
        {sources.length > 0 && (
          <Entry label="Source" wide>{sources.map((s, i) => <p key={i}>{s.page != null && `p. ${s.page} `}“{s.quote}”</p>)}</Entry>
        )}
      </dl>
      {settings.length > 0 && (
        <>
          <h3 className="swb-more-read">More settings</h3>
          <dl className="swb-details">
            {settings.map(([label, content]) => typeof content === "string"
              ? <Entry key={label} label={label} wide={content.length > 40}>{content}</Entry>
              : <Entry key={label} label={label} wide><Keywords words={content} /></Entry>)}
          </dl>
        </>
      )}
    </>
  );
}
