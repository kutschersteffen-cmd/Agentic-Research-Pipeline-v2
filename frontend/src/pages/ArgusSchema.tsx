import { addedTo } from "../lib/addedTo";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { savedApi, savedProfilesQuery } from "../lib/argusSaved";
import { api } from "../api/client";
import { FlowSetup } from "../components/argus/FlowSetup";
import { FlowRules, type UnsavedRules } from "../components/argus/FlowRules";
import { rulesLine } from "../lib/argusFlowRules";
import { errorDetail } from "../lib/barrier";
import { docTypeLabel, newestVersions } from "../lib/argusFlow";
import { newSchemaHref } from "../lib/schemaAddress";
import { isNumber, KIND_NAMES, WHOSE_NAMES } from "../lib/schemaTemplate";
import { SchemaModal } from "../features/transition/workbench/SchemaModal";
import { versioned } from "../lib/argusStart";
import { ruleSentence } from "../lib/ruleSentence";
import { isicName } from "../lib/isicNames";
import type { ArgusFlow as Flow, DataPointSchema, FieldDefinition } from "../types";
import { GAP } from "../lib/gap";

type SavedSchema = { schema_id: string; version: number; name: string; release_flag: boolean; field_count: number };
type Choice = NonNullable<Flow["schema_choice"]>;

const asChoice = (c: Partial<Choice> & Pick<Choice, "kind">): Choice => ({ schema_id: null, version: null, profile: null, pinned: false, ...c });

/** A long "Look in" text shows three lines and Show more; a text that fits shows no button. */
function Clamped({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const [clipped, setClipped] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || open) return; // while open nothing is clipped: keep the button for Show less
    const measure = () => setClipped(el.scrollHeight > el.clientHeight + 1);
    measure();
    const ro = new ResizeObserver(measure); // a narrower column clips a text that fitted
    ro.observe(el);
    return () => ro.disconnect();
  }, [open, text]);
  return (
    <div>
      <div ref={ref} className={open ? undefined : "argus-clamp"}>{text}</div>
      {clipped && (
        <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show less" : "Show more"}
        </button>
      )}
    </div>
  );
}

/** What a value of this field must meet: its limits and its rules, one sentence each. */
function fieldChecks(f: FieldDefinition, fields: FieldDefinition[]): string[] {
  const c = f.check_config;
  const named = (ids: string[]) => ids.map((id) => fields.find((x) => x.field_id === id)?.name ?? id).join(", ");
  return [
    c?.non_negative && "Not negative.",
    c?.min_value != null && `At least ${c.min_value}.`,
    c?.max_value != null && `At most ${c.max_value}.`,
    c?.part_of && `Part of ${named([c.part_of])}.`,
    c?.sum_of?.length && `The sum of ${named(c.sum_of)}.`,
    c?.le_of?.length && `Not more than ${named(c.le_of)}.`,
    ...(f.rules ?? []).map((r) => ruleSentence(r, f.field_id, fields)),
  ].filter((x): x is string => !!x);
}

/** One labelled entry of a field, `—` when the schema leaves it empty. */
function Entry({ label, children }: { label: string; children?: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children || "—"}</dd></div>;
}

/** One field of the chosen schema with everything the extraction reads from it, as the Schema Workbench defines it. */
function FieldRow({ field: f, fields }: { field: FieldDefinition; fields: FieldDefinition[] }) {
  const docs = f.document_routing?.doc_types?.length ? f.document_routing.doc_types : f.source_doc_types;
  const only = f.applicability_rules;
  const applies = [...(only?.sector_codes ?? []).map(isicName), ...(only?.countries ?? []), ...(only?.regimes ?? [])];
  const checks = fieldChecks(f, fields);
  return (
    <tr>
      <td data-label="Field">
        <div>
          <span className="xbrl-name">{f.name}</span>
          <span className="xbrl-sub">{[f.data_type.replaceAll("_", " "), f.unit, f.required ? "required" : null].filter(Boolean).join(GAP)}</span>
          {!!f.allowed_values?.length && <span className="xbrl-sub">{f.allowed_values.join(", ")}</span>}
        </div>
      </td>
      <td data-label="Definition and instructions">
        <dl>
          <Entry label="What it asks">{f.description}</Entry>
          <Entry label="Whose value">{f.whose && [WHOSE_NAMES[f.whose], f.part].filter(Boolean).join(": ")}</Entry>
          {isNumber(f) && <Entry label="Which value">{f.value_kind && KIND_NAMES[f.value_kind]}</Entry>}
          <Entry label="What counts">{addedTo(f.description, f.extraction_instructions) && <Clamped text={addedTo(f.description, f.extraction_instructions)} />}</Entry>
        </dl>
      </td>
      <td data-label="Search terms">
        <dl>
          <Entry label="Words for the value">{f.seed_keywords?.join(", ")}</Entry>
          <Entry label="Excluded keywords">{f.exclusion_keywords?.join(", ")}</Entry>
        </dl>
      </td>
      <td data-label="Where to look">
        <dl>
          <Entry label="Document types">{docs?.length ? docs.map((d) => docTypeLabel(String(d))).join(", ") : "All"}</Entry>
          <Entry label="Sections">{f.document_routing?.sections?.join(", ") || "All"}</Entry>
          <Entry label="Only for">{applies.length ? <Clamped text={applies.join("; ")} /> : "All companies"}</Entry>
        </dl>
      </td>
      <td data-label="Checks">{checks.length ? <ul>{checks.map((x) => <li key={x}>{x}</li>)}</ul> : "—"}</td>
    </tr>
  );
}

/** One of the three parts of the Extraction Profile: closed it says in one line what is chosen, open it shows the details. */
function Part({ n, title, line, startOpen = false, children }: { n: number; title: string; line: string; startOpen?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(startOpen);
  return (
    <details className="argus-part" aria-label={title} open={open} onToggle={(e) => e.target === e.currentTarget && setOpen(e.currentTarget.open)}>
      <summary><h2><i>{n}</i>{title}</h2><span>{line}</span></summary>
      <div className="argus-part-body">{children}</div>
    </details>
  );
}

/** A profile saved on the Check step, put on this extraction: its schema, settings and rules replace the ones below. */
function SavedProfiles({ flow, busy, act }: { flow: Flow; busy: boolean; act: (fn: () => Promise<Flow | void>) => void }) {
  const saved = useQuery(savedProfilesQuery).data ?? [];
  const [pick, setPick] = useState("");
  if (!saved.length || flow.run_id || flow.project_id) return null;
  return (
    <div className="argus-saved-profile">
      <label htmlFor="argus-saved-profile">Saved profile</label>
      <select id="argus-saved-profile" value={pick} disabled={busy} onChange={(e) => setPick(e.target.value)}>
        <option value="">Choose one…</option>
        {saved.map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}
      </select>
      <button type="button" className="secondary" disabled={busy || !pick} aria-busy={busy} onClick={() => act(() => savedApi.useProfile(flow.flow_id, pick))}>Use profile</button>
      <span className="muted">Replaces the schema, settings and rules below.</span>
    </div>
  );
}

/** The closed Settings part in one line. */
function settingsLine({ settings }: Flow): string {
  const n = Object.values(settings.overrides ?? {}).filter((v) => v !== null && v !== undefined).length;
  return `${settings.profile ?? "Standard"}${n ? `${GAP}${n} ${n === 1 ? "setting" : "settings"} changed for this extraction` : ""}`;
}

/** The Profile step of an Argus flow in three parts: the schema to extract with (chosen here, made and changed in the Schema
 * Workbench) with everything its fields say, the settings of the run, and the rules its values must meet. */
export function ArgusSchema({ flow, busy, act, unsavedRules }: { flow: Flow; busy: boolean; act: (fn: () => Promise<Flow | void>) => void; unsavedRules?: UnsavedRules }) {
  const [saved, setSaved] = useState<SavedSchema[]>([]);
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const id = flow.flow_id;
  const [gone, setGone] = useState(false); // the chosen schema no longer exists
  const [loadError, setLoadError] = useState("");
  const [open, setOpen] = useState(false); // the chosen schema stands in a window
  const [readAgain, setReadAgain] = useState(0); // goes up when the window closes: the schema may have changed in it
  const [unsaved, setUnsaved] = useState(false); // rules changed and not saved
  const [lost, setLost] = useState(0); // fields whose rules went with the last change of schema
  const ownRef = useRef<UnsavedRules["current"]>(null);
  const pending = unsavedRules ?? ownRef;
  const choice = flow.schema_choice ?? null;

  // Leaving the page saves the rules typed on it, as every setting saves itself.
  useEffect(() => () => {
    const save = pending.current;
    pending.current = null;
    if (save) void act(save);
  }, [pending, act]);

  useEffect(() => {
    api.listSchemas().then((s) => setSaved(newestVersions(s)), (e: Error) => setLoadError(errorDetail(e)));
  }, [readAgain]);
  useEffect(() => setSchema(null), [choice?.kind, choice?.schema_id, choice?.version]);
  useEffect(() => {
    if (choice?.kind) setGone(false);
    if (choice?.kind !== "schema" || !choice.schema_id || !choice.version) return;
    let live = true; // a slower answer for an earlier choice must not replace this one
    api.getSchema(choice.schema_id, choice.version).then((s) => live && setSchema(s), (e: Error) => {
      if (!live) return;
      if (!/^404: /.test(e.message)) return setLoadError(errorDetail(e));
      setGone(true); // deleted since it was chosen: clear the choice, or the start button waits on it for ever
      act(() => api.patchArgusFlow(id, { schema_choice: null, repeat: {} }));
    });
    return () => {
      live = false;
    };
  }, [choice?.kind, choice?.schema_id, choice?.version, act, id, readAgain]);

  const choose = (c: Partial<Choice> & Pick<Choice, "kind">) =>
    act(async () => {
      const before = (await pending.current?.().catch(() => null)) ?? flow; // rules typed for a field the next schema has too move on with it
      pending.current = null;
      const after = await api.patchArgusFlow(id, { schema_choice: asChoice(c), repeat: {} });
      setLost(Object.keys(before.field_rules ?? {}).filter((f) => !after.field_rules?.[f]).length);
      return after;
    });
  const newer = saved.find((s) => schema && s.schema_id === schema.schema_id && s.version > (schema.version ?? 1));
  const isChosen = (s: SavedSchema) => choice?.kind === "schema" && choice.schema_id === s.schema_id && choice.version === s.version;

  return (
    <div className="argus-schema">
      {loadError && <p className="error-text" role="alert">{loadError}</p>}
      {gone && <p className="error-text" role="alert">The schema chosen earlier no longer exists. Choose another.</p>}
      {lost > 0 && <p className="muted" role="status">The rules you changed for {lost} {lost === 1 ? "field" : "fields"} belong to the earlier schema and were removed.</p>}
      {flow.desk_chat && (
        <section className="banner argus-desk-banner" aria-label="From Research Desk">
          <span className="argus-kicker">FROM RESEARCH DESK</span>
          <p>
            Started from the chat "{flow.desk_chat.title}". {flow.desk_chat.fields} {flow.desk_chat.fields === 1 ? "field was" : "fields were"} taken over from that answer.{" "}
            <a href={"#/argus/desk/" + flow.desk_chat.chat_id}>Back to the chat</a>
          </p>
        </section>
      )}
      <SavedProfiles flow={flow} busy={busy} act={act} />
      <div className="argus-profile">
        <Part n={1} title="Schema" line={schema ? `${versioned(schema.name, schema.version)}${GAP}${schema.release_flag ? "released" : "draft"}${GAP}${schema.fields.length} ${schema.fields.length === 1 ? "field" : "fields"}` : "Not chosen yet"} startOpen>
          <div className="argus-schema-cols">
            <section className="card argus-schema-pick" aria-label="What to extract">
              <div className="argus-schema-way">
                {saved.length === 0 ? (
                  <p className="muted">No schema yet. Create the first one in the Schema Workbench.</p>
                ) : (
                  <label className="field-label">
                    <span>Saved schema</span>
                    <select
                      id="argus-saved-schema"
                      value={String(saved.findIndex(isChosen))}
                      disabled={busy}
                      onChange={(e) => {
                        const s = saved[Number(e.target.value)];
                        if (s) choose({ kind: "schema", schema_id: s.schema_id, version: s.version });
                      }}
                    >
                      {/* the study keeps the version it was set up with, also when a newer one exists */}
                      <option value="-1" disabled>{schema && !saved.some(isChosen) ? `${versioned(schema.name, schema.version)}, not the newest version` : "Choose one…"}</option>
                      {[true, false].map((rel) => (
                        <optgroup key={String(rel)} label={rel ? "Released" : "Draft"}>
                          {saved.map((s, i) => !!s.release_flag === rel && (
                            <option key={`${s.schema_id}:${s.version}`} value={i}>
                              {versioned(s.name, s.version)}, {s.field_count} {s.field_count === 1 ? "field" : "fields"}
                            </option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              <p className="argus-schema-links">
                {schema && <button type="button" className="link-button" onClick={() => setOpen(true)}>Open this schema</button>}
                <a href={newSchemaHref()}>New schema</a>
              </p>
              {newer && <p role="status">v{newer.version} is newer. <button type="button" className="link-button" disabled={busy} onClick={() => choose({ kind: "schema", schema_id: newer.schema_id, version: newer.version })}>Use v{newer.version}</button></p>}
              {open && schema?.schema_id && <SchemaModal schemaId={schema.schema_id} onClose={() => { setOpen(false); setReadAgain((n) => n + 1); }} />}
            </section>

            <section className="argus-schema-fields" aria-label="Fields">
              {!schema ? (
                <p className="muted">Choose a schema. Its fields are listed here.</p>
              ) : (
                <>
                  <div className="table-wrap" tabIndex={0} role="region" aria-label="Fields of the schema">
                    <table className="data-table stack-on-phone" aria-label="Fields to extract">
                      <thead>
                        <tr>
                          <th scope="col">Field</th>
                          <th scope="col">Definition and instructions</th>
                          <th scope="col">Search terms</th>
                          <th scope="col">Where to look</th>
                          <th scope="col">Checks</th>
                        </tr>
                      </thead>
                      <tbody>
                        {schema.fields.map((f) => <FieldRow key={f.field_id} field={f} fields={schema.fields} />)}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </section>
          </div>
        </Part>
        <Part n={2} title="Settings" line={settingsLine(flow)}>
          <FlowSetup flow={flow} busy={busy} act={act} />
        </Part>
        <Part n={3} title="Rules" line={schema ? `${rulesLine(flow)}${unsaved ? `${GAP}not saved yet` : ""}` : "Choose a schema first"}>
          {schema ? <FlowRules flow={flow} schema={schema} busy={busy} act={act} onDirty={setUnsaved} unsaved={pending} /> : <p className="muted">Choose a schema first. Its rules are listed here.</p>}
        </Part>
      </div>
    </div>
  );
}
