import type { components } from "../../api/schema.gen";
import { Modal } from "../../components/ui/Modal";
import { schemaHref } from "../../lib/schemaAddress";
import { Failure, Loading, Note, Section, useRights } from "../theme-builder/parts";
import { buildSchema, refOf, useSchema, useThemeAction, type ThemeState } from "../theme-builder/themeApi";

type SchemaField = components["schemas"]["FieldDefinition"];

const TYPE_NAME: Record<string, string> = { percentage: "Percentage", currency_amount: "Amount", string: "Text", enum: "Choice", number: "Number", boolean: "Yes or no", date: "Date" };
const HANDED_OVER = [
  ["4 percentages", "Share of revenue, CapEx and OpEx, and R&D intensity"],
  ["12 pieces of evidence", "Revenue, CapEx and R&D amounts, R&D programme, milestone, capacity, orders, partnerships, news, and three stage checks"],
  ["Search words", "From the activity and from the approved boxes of the graph"],
];

const typeOf = (f: SchemaField) => TYPE_NAME[f.data_type] ?? f.data_type;
const capital = (s: string) => s.replace(/^./, (c) => c.toUpperCase());
/** A generated field is named `<activity>: <value>`; a field added in the Schema Workbench may have no activity. */
function splitName(f: SchemaField): [activity: string, value: string] {
  const at = f.name.lastIndexOf(": ");
  return at < 0 ? ["Added in the Schema Workbench", f.name] : [f.name.slice(0, at), f.name.slice(at + 2)];
}

function byActivity(fields: SchemaField[]) {
  const groups = new Map<string, SchemaField[]>();
  for (const f of fields) groups.set(splitName(f)[0], [...(groups.get(splitName(f)[0]) ?? []), f]);
  return [...groups];
}

/** The words every field of an activity is searched with: the activity's own and those of the approved boxes. */
const sharedWords = (fields: SchemaField[]) => (fields[0]?.seed_keywords ?? []).filter((w) => fields.every((f) => (f.seed_keywords ?? []).includes(w)));

/** The window "Schema" of Theme Machine. Before the approval it says what the schema gets for each activity; after it, the values ARP built from the approved graph.
 * They are read here and changed in the Schema Workbench. */
export function SchemaWindow({ theme, onClose }: { theme: ThemeState; onClose: () => void }) {
  return (
    <Modal title="Schema" onClose={onClose}>
      {theme.status === "approved" ? <Values theme={theme} /> : <SchemaGets />}
    </Modal>
  );
}

function SchemaGets() {
  return (
    <div className="tb-table-wrap">
      <table className="tb-table" aria-label="What the schema gets for each activity">
        <thead><tr><th colSpan={2}>What the schema gets for each activity</th></tr></thead>
        <tbody>{HANDED_OVER.map(([what, text]) => <tr key={what}><td className="tb-nowrap"><strong>{what}</strong></td><td>{text}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

function Values({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const schema = useSchema(ref);
  const build = useThemeAction(() => buildSchema(ref));
  const fields = schema.data?.fields ?? [];
  const waits = theme.next_step === "machine"; // only a draft, with chosen values, that nobody approved yet
  return (
    <div className="tb-page">
      <p className="tb-intro">ARP built this list from the approved graph. A run looks for these values in every filing. To change them, open the Schema Workbench.</p>
      <Failure of={schema.error ?? build.error} />
      {schema.isPending && <Loading />}
      {schema.data === null && waits && <Note>ARP built a draft of this schema. It is not approved yet, so no run can use it. You can read its values in the Schema Workbench.</Note>}
      {schema.data === null && !waits && (
        <Note action={canEdit && <button type="button" disabled={build.isPending} aria-busy={build.isPending} onClick={() => build.mutate(undefined)}>Build the schema</button>}>This theme was approved before ARP built schemas by itself.</Note>
      )}
      {(schema.data || waits) && <div className="tb-actions"><a className="button-link secondary" href={schemaHref(`sch_${theme.taxonomy_id}_v${theme.version}`)}>Open in Schema Workbench</a></div>}
      {(schema.data?.version ?? 1) > 1 && <Note>Changed in the Schema Workbench: schema version {schema.data?.version} is released. New runs use it.</Note>}
      {byActivity(fields).map(([activity, values]) => (
        <Section key={activity} title={`${activity}, ${values.length} values`}>
          <table className="tb-table" aria-label={activity}>
            <thead><tr><th>Value</th><th className="tb-w-type">Type</th></tr></thead>
            <tbody>
              {values.map((f) => (
                <tr key={f.field_id}>
                  <td>
                    <details>
                      <summary>{capital(splitName(f)[1])}</summary>
                      <p>{f.description}</p>
                      <h3>What ARP is told to look for</h3>
                      <p>{f.extraction_instructions}</p>
                      <h3>Search words</h3>
                      <p>{(f.seed_keywords ?? []).join(", ") || "None"}</p>
                    </details>
                  </td>
                  <td>{typeOf(f)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {sharedWords(values).length > 0 && <p className="muted"><strong>Search words from the graph:</strong> {sharedWords(values).join(", ")}</p>}
        </Section>
      ))}
    </div>
  );
}
