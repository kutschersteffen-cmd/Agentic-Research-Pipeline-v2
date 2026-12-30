import type { components } from "../../api/schema.gen";
import { useMe } from "../../lib/reviewer";
import { schemaHref } from "../../lib/schemaAddress";
import { stepHref } from "./address";
import { Failure, Loading, Note, Section, SidePanel, StepPage, usePick, useRights } from "./parts";
import { approveSchema, buildSchema, refOf, useSchema, useThemeAction, type ThemeState } from "./themeApi";

type SchemaField = components["schemas"]["FieldDefinition"];

const QUESTION = "What do we look for in the filings?";
const TYPE_NAME: Record<string, string> = { percentage: "Percentage", currency_amount: "Amount", string: "Text", enum: "Choice", number: "Number", boolean: "Yes or no", date: "Date" };

const typeOf = (f: SchemaField) => TYPE_NAME[f.data_type] ?? f.data_type;
/** A generated field is named `<activity>: <value>`; a field added in the Schema Workbench may have no activity. */
export function splitName(f: SchemaField): [activity: string, value: string] {
  const at = f.name.lastIndexOf(": ");
  return at < 0 ? ["Added in the Schema Workbench", f.name] : [f.name.slice(0, at), f.name.slice(at + 2)];
}

export function byActivity(fields: SchemaField[]) {
  const groups = new Map<string, SchemaField[]>();
  for (const f of fields) groups.set(splitName(f)[0], [...(groups.get(splitName(f)[0]) ?? []), f]);
  return [...groups];
}

/** The words every field of an activity is searched with: the activity's own and those of the approved boxes. */
const sharedWords = (fields: SchemaField[]) => (fields[0]?.seed_keywords ?? []).filter((w) => fields.every((f) => (f.seed_keywords ?? []).includes(w)));

/** Step 3: the schema ARP generated from the approved graph. It is read here and changed in the Schema Workbench. */
export function SchemaStep({ theme }: { theme: ThemeState | null }) {
  if (theme?.status !== "approved") {
    return (
      <StepPage title="Schema" theme={theme ?? undefined} question={QUESTION} intro="ARP builds the schema from the approved graph.">
        <Note action={<a className="button-link" href={stepHref("activities", theme && refOf(theme))}>Go to Activities</a>}>The theme is not approved yet, so there is no schema.</Note>
      </StepPage>
    );
  }
  return <ReadSchema theme={theme} />;
}

function ReadSchema({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const me = useMe();
  const schema = useSchema(ref);
  const build = useThemeAction(() => buildSchema(ref));
  const approve = useThemeAction(() => approveSchema(ref));
  const waits = theme.next_step === "machine"; // a draft with chosen values that nobody approved yet
  const { picked, pick, close } = usePick<string>();
  const workbench = schemaHref(`sch_${theme.taxonomy_id}_v${theme.version}`);
  const fields = schema.data?.fields ?? [];
  const field = fields.find((f) => f.field_id === picked);
  return (
    <StepPage
      title="Schema" theme={theme} question={QUESTION}
      intro="ARP built this list from the approved graph. A run looks for these values in every filing. To change them, open the Schema Workbench in Design Studio."
      actions={waits ? <>
        <a className="button-link secondary" href={workbench}>Open in Schema Workbench</a>
        {me?.role === "approver" && <button type="button" disabled={approve.isPending} aria-busy={approve.isPending} onClick={() => approve.mutate(undefined)}>Approve schema</button>}
      </> : schema.data && <>
        <a className="button-link secondary" href={workbench}>Open in Schema Workbench</a>
        <a className="button-link" href={stepHref("companies", ref)}>Next: Companies</a>
      </>}
    >
      <Failure of={schema.error ?? build.error ?? approve.error} />
      {schema.isPending && <Loading />}
      {schema.data === null && waits && (
        <Note>ARP built a draft of this schema. It is not approved yet, so no run can use it. {me?.role === "approver" ? "Approve it to go on." : "An approver has to approve it."}</Note>
      )}
      {schema.data === null && !waits && (
        <Note action={canEdit && <button type="button" disabled={build.isPending} aria-busy={build.isPending} onClick={() => build.mutate(undefined)}>Build the schema</button>}>This theme was approved before ARP built schemas by itself.</Note>
      )}
      {(schema.data?.version ?? 1) > 1 && <Note>Changed in the Schema Workbench: schema version {schema.data?.version} is released. New runs use it.</Note>}
      {byActivity(fields).map(([activity, values]) => (
        <Section key={activity} title={`${activity}, ${values.length} values`}>
          <div className="tb-halves">
            {[values.slice(0, Math.ceil(values.length / 2)), values.slice(Math.ceil(values.length / 2))].map((half, i) => half.length > 0 && (
              <table key={i} className="tb-table" aria-label={`${activity}, part ${i + 1}`}>
                <thead><tr><th>Value</th><th className="tb-w-type">Type</th></tr></thead>
                <tbody>
                  {half.map((f) => (
                    <tr key={f.field_id} aria-selected={picked === f.field_id}>
                      <td><button type="button" className="tb-link" onClick={() => pick(f.field_id ?? "")}>{splitName(f)[1].replace(/^./, (c) => c.toUpperCase())}</button></td>
                      <td>{typeOf(f)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ))}
          </div>
          {sharedWords(values).length > 0 && <p className="muted"><strong>Search words from the graph:</strong> {sharedWords(values).join(", ")}</p>}
        </Section>
      ))}
      {field && (
        <SidePanel title={splitName(field)[1].replace(/^./, (c) => c.toUpperCase())} onClose={close}>
          <p>{typeOf(field)}. {field.description}</p>
          <h3>What ARP is told to look for</h3>
          <p>{field.extraction_instructions}</p>
          <h3>Search words</h3>
          <p>{(field.seed_keywords ?? []).join(", ") || "None"}</p>
          <h3>Where it comes from</h3>
          <p>From the activity “{splitName(field)[0]}” in the graph.</p>
          <div className="tb-actions"><a className="button-link secondary" href={workbench}>Change in Schema Workbench</a></div>
        </SidePanel>
      )}
    </StepPage>
  );
}
