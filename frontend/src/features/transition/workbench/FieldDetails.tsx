import { addedTo } from "../../../lib/addedTo";
import type { ReactNode } from "react";
import type { FieldDefinition } from "../../../types";
import { docTypesOf, docTypesText, formOf, TYPE_NAMES } from "./fieldForm";
import { schemaRules } from "../../../lib/fieldRules";
import { isNumber, KIND_NAMES, openEntries, plausibilityOf, WHOSE_NAMES } from "../../../lib/schemaTemplate";
import { readAs } from "./fieldMeaning";
import { settingsEntries } from "./fieldSettings";

/** One line of a details list: what it is, and its content. */
export function Entry({ label, wide = false, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return <div className={wide ? "swb-wide" : undefined}><dt>{label}</dt><dd>{children}</dd></div>;
}

const Keywords = ({ words }: { words: string[] }) =>
  words.length ? <ul className="swb-words">{words.map((w) => <li key={w} className="swb-word">{w}</li>)}</ul> : <>—</>;

/** An entry the template asks for and the field does not have yet. */
export const Missing = () => <span className="swb-missing">Missing</span>;

/** Everything a person reads about one field of `fields`. */
export function FieldDetails({ field, fields, item }: { field: FieldDefinition; fields: FieldDefinition[]; item: string | null }) {
  const gaps = openEntries(field);
  /** The content of an entry, `Missing` when the template still asks for it, else a dash. */
  const filled = (entry: string, content: ReactNode) => content || (gaps.includes(entry) ? <Missing /> : "—");
  const sentence = readAs(formOf(field), item);
  const rules = [...schemaRules(fields).filter((r) => r.field_id === field.field_id).map((r) => r.sentence), ...plausibilityOf([field]).flatMap((p) => p.sentences)];
  const sources = field.source_refs ?? [];
  const settings = settingsEntries(formOf(field), fields);
  return (
    <>
      <dl className="swb-details">
        <Entry label="Type">{TYPE_NAMES[field.data_type]}</Entry>
        <Entry label="Unit">{filled("Unit", field.unit || (field.unit_as_printed ? "As printed in the report" : field.data_type === "currency_amount" && "Currency of the report"))}</Entry>
        {!field.derived_rule && <Entry label="Document type">{docTypesText(docTypesOf(field), field.document_routing ? ", then " : ", ")}</Entry>}
        <Entry label="Technical id"><code>{field.field_id}</code></Entry>
        <Entry label="Whose value">{item ? `Each ${item.toLowerCase()}` : filled("Whose value", field.whose && WHOSE_NAMES[field.whose])}</Entry>
        {isNumber(field) && <Entry label="Which value">{filled("Which value", field.value_kind && KIND_NAMES[field.value_kind])}</Entry>}
        {(field.measured_against || gaps.includes("Measured against")) && <Entry label="Measured against">{filled("Measured against", field.measured_against)}</Entry>}
        {field.group && <Entry label="Group">{field.group}</Entry>}
        {field.whose === "part" && <Entry label="Which part">{filled("Which part", field.part)}</Entry>}
        {sentence && <Entry label="ARP looks for" wide>{sentence[0].toUpperCase() + sentence.slice(1)}</Entry>}
        {field.data_type === "enum" && <Entry label="Choices" wide><Keywords words={field.allowed_values ?? []} /></Entry>}
        <Entry label="What it asks" wide>{filled("What it asks", field.description)}</Entry>
        {addedTo(field.description, field.extraction_instructions) && <Entry label="What counts" wide>{addedTo(field.description, field.extraction_instructions)}</Entry>}
        {(field.does_not_count || gaps.includes("What does not count")) && <Entry label="What does not count" wide>{filled("What does not count", field.does_not_count)}</Entry>}
        {([["Words for the value", field.seed_keywords], ["Words for the part", field.part_words], ["Excluded keywords", field.exclusion_keywords], ["Section headings", field.document_routing?.sections]] as const).map(([label, words]) => words?.length || gaps.includes(label) ? <Entry key={label} label={label} wide>{words?.length ? <Keywords words={words} /> : null}{gaps.includes(label) && <Missing />}</Entry> : null)}
        {rules.length > 0 && <Entry label="Check rules" wide>{rules.map((r) => <p key={r}>{r}</p>)}</Entry>}
        {gaps.includes("Limits of the value") && <Entry label="Limits of the value" wide><Missing /></Entry>}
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
