import type { ReactNode } from "react";
import type { FieldDefinition } from "../../../types";
import { docTypesOf, docTypesText, TYPE_NAMES } from "./fieldForm";

/** One line of a details list: what it is, and its content. */
export function Entry({ label, wide = false, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return <div className={wide ? "swb-wide" : undefined}><dt>{label}</dt><dd>{children}</dd></div>;
}

const Keywords = ({ words }: { words: string[] }) =>
  words.length ? <ul className="swb-words">{words.map((w) => <li key={w} className="swb-word">{w}</li>)}</ul> : <>—</>;

/** Everything a person reads about one field. */
export function FieldDetails({ field }: { field: FieldDefinition }) {
  const sources = field.source_refs ?? [];
  return (
    <dl className="swb-details">
      <Entry label="Type">{TYPE_NAMES[field.data_type]}</Entry>
      <Entry label="Unit">{field.unit || "—"}</Entry>
      {field.data_type === "enum" && <Entry label="Choices" wide><Keywords words={field.allowed_values ?? []} /></Entry>}
      <Entry label="What it asks" wide>{field.description || "—"}</Entry>
      <Entry label="Extraction instructions" wide>{field.extraction_instructions || "—"}</Entry>
      <Entry label="Seed keywords"><Keywords words={field.seed_keywords} /></Entry>
      <Entry label="Excluded keywords"><Keywords words={field.exclusion_keywords ?? []} /></Entry>
      <Entry label="Section headings"><Keywords words={field.document_routing?.sections ?? []} /></Entry>
      <Entry label="Document type">{docTypesText(docTypesOf(field))}</Entry>
      <Entry label="Technical id"><code>{field.field_id}</code></Entry>
      {sources.length > 0 && (
        <Entry label="Source" wide>{sources.map((s, i) => <p key={i}>{s.page != null && `p. ${s.page} `}“{s.quote}”</p>)}</Entry>
      )}
    </dl>
  );
}
