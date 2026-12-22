import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import { FlowSetup } from "../components/argus/FlowSetup";
import { errorDetail } from "../lib/barrier";
import { docTypeLabel, newestVersions } from "../lib/argusFlow";
import { ruleSentence } from "../lib/ruleSentence";
import type { ArgusFlow as Flow, DataPointSchema, FieldDefinition } from "../types";

type SavedSchema = { schema_id: string; version: number; name: string; release_flag: boolean; field_count: number };
type Choice = NonNullable<Flow["schema_choice"]>;

const asChoice = (c: Partial<Choice> & Pick<Choice, "kind">): Choice => ({ schema_id: null, version: null, profile: null, pinned: false, ...c });
const WORKBENCH = "#/definitions/extraction";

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
  const applies = [...(only?.sector_codes ?? []).map((x) => `sector ${x}`), ...(only?.countries ?? []), ...(only?.regimes ?? [])];
  const checks = fieldChecks(f, fields);
  return (
    <tr>
      <td data-label="Field">
        <div>
          <span className="xbrl-name">{f.name}</span>
          <span className="xbrl-sub">{[f.data_type, f.unit, f.required ? "required" : null].filter(Boolean).join(" · ")}</span>
          {!!f.allowed_values?.length && <span className="xbrl-sub">{f.allowed_values.join(", ")}</span>}
        </div>
      </td>
      <td data-label="Definition and instructions">
        <dl>
          <Entry label="What it means">{f.description}</Entry>
          <Entry label="Extraction instructions">{f.extraction_instructions && <Clamped text={f.extraction_instructions} />}</Entry>
        </dl>
      </td>
      <td data-label="Search terms">
        <dl>
          <Entry label="Keywords">{f.seed_keywords?.join(", ")}</Entry>
          <Entry label="Search queries">{f.search_queries?.join(" · ")}</Entry>
        </dl>
      </td>
      <td data-label="Where to look">
        <dl>
          <Entry label="Document types">{docs?.length ? docs.map((d) => docTypeLabel(String(d))).join(", ") : "All"}</Entry>
          <Entry label="Sections">{f.document_routing?.sections?.join(", ") || "All"}</Entry>
          <Entry label="Applies to">{applies.join(", ") || "All companies"}</Entry>
        </dl>
      </td>
      <td data-label="Checks">{checks.length ? <ul>{checks.map((x) => <li key={x}>{x}</li>)}</ul> : "—"}</td>
    </tr>
  );
}

/** The Profile step of an Argus flow: the schema to extract with (chosen here, made and changed in the Schema Workbench), its
 * fields and the repeat warning. The settings are beside it. */
export function ArgusSchema({ flow, busy, act }: { flow: Flow; busy: boolean; act: (fn: () => Promise<Flow | void>) => void }) {
  const [saved, setSaved] = useState<SavedSchema[]>([]);
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const id = flow.flow_id;
  const [gone, setGone] = useState(false); // the chosen schema no longer exists
  const [loadError, setLoadError] = useState("");
  const choice = flow.schema_choice ?? null;

  useEffect(() => {
    api.listSchemas().then((s) => setSaved(newestVersions(s)), (e: Error) => setLoadError(errorDetail(e)));
  }, []);
  const runType = "extraction";
  useEffect(() => {
    setSchema(null);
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
  }, [choice?.kind, choice?.schema_id, choice?.version, act, id]);

  const choose = (c: Partial<Choice> & Pick<Choice, "kind">) =>
    act(() => api.patchArgusFlow(id, { schema_choice: asChoice(c), repeat: {} }));
  const same = flow.repeat_rows.filter((r) => r.kind === "same");
  const nameOf = (cid: string) => flow.companies.find((c) => c.company_id === cid)?.name ?? cid;
  const isChosen = (s: SavedSchema) => choice?.kind === "schema" && choice.schema_id === s.schema_id && choice.version === s.version;

  return (
    <div className="argus-schema">
      {loadError && <p className="error-text" role="alert">{loadError}</p>}
      {gone && <p className="error-text" role="alert">The schema chosen earlier no longer exists. Choose another.</p>}
      {flow.desk_chat && (
        <section className="banner argus-desk-banner" aria-label="From Research Desk">
          <span className="argus-kicker">FROM RESEARCH DESK</span>
          <p>
            Started from the chat "{flow.desk_chat.title}". {flow.desk_chat.fields} {flow.desk_chat.fields === 1 ? "field was" : "fields were"} taken over from that answer.{" "}
            <a href={"#/argus/desk/" + flow.desk_chat.chat_id}>Back to the chat</a>
          </p>
        </section>
      )}
      <div className="argus-profile">
        <div className="argus-profile-main">
          <div className="argus-schema-cols">
            <section className="card argus-schema-pick" aria-label="What to extract">
              <div className="argus-schema-way">
                <h2>Schema</h2>
                {saved.length === 0 ? (
                  <p className="muted">No schema yet. Create the first one in the Schema Workbench.</p>
                ) : (
                  <label className="field-label">
                    <span className="visually-hidden">Saved schema</span>
                    <select
                      id="argus-saved-schema"
                      value={String(saved.findIndex(isChosen))}
                      disabled={busy}
                      onChange={(e) => {
                        const s = saved[Number(e.target.value)];
                        if (s) choose({ kind: "schema", schema_id: s.schema_id, version: s.version });
                      }}
                    >
                      <option value="-1" disabled>Choose one…</option>
                      {[true, false].map((rel) => (
                        <optgroup key={String(rel)} label={rel ? "Released" : "Draft"}>
                          {saved.map((s, i) => !!s.release_flag === rel && (
                            <option key={`${s.schema_id}:${s.version}`} value={i}>
                              {s.name} v{s.version} · {s.field_count} {s.field_count === 1 ? "field" : "fields"}
                            </option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              <p className="argus-schema-links">
                {schema && <a href={`${WORKBENCH}/${encodeURIComponent(schema.schema_id)}`}>Open this schema in Schema Workbench</a>}
                <a href={WORKBENCH}>Create a new schema</a>
              </p>
            </section>

            <section className="argus-schema-fields" aria-label="Fields">
              {!schema ? (
                <p className="muted">Choose a schema. Its fields are listed here.</p>
              ) : (
                <>
                  <h2>
                    {schema.name}
                    <span className="muted"> v{schema.version} · {schema.release_flag ? "released" : "draft"} · {schema.fields.length} {schema.fields.length === 1 ? "field" : "fields"}</span>
                  </h2>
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
        </div>
        <aside className="argus-profile-settings" aria-label="Settings">
          <h2>Settings</h2>
          <FlowSetup flow={flow} busy={busy} act={act} />
        </aside>
      </div>

      {same.length > 0 && (
        <section className="banner banner-warning argus-repeat" aria-label="Extracted before from the same files">
          <p>These companies were extracted before with this version from the same files. Choose for each one:</p>
          <ul>
            {same.map((r) => (
              <li key={r.company_id}>
                <span>
                  <strong>{nameOf(r.company_id)}</strong> · {r.date} · {r.approved} approved · {r.waiting} waiting
                </span>
                <span className="argus-repeat-choices">
                  <button type="button" className="secondary" aria-pressed={flow.repeat[r.company_id] === "skip"} disabled={busy}
                    onClick={() => act(() => api.patchArgusFlow(id, { repeat: { ...flow.repeat, [r.company_id]: "skip" } }))}>
                    Skip, keep earlier results
                  </button>
                  <button type="button" className="secondary" aria-pressed={flow.repeat[r.company_id] === "run"} disabled={busy}
                    onClick={() => act(() => api.patchArgusFlow(id, { repeat: { ...flow.repeat, [r.company_id]: "run" } }))}>
                    Run again
                  </button>
                  <a href={`#/review/${runType}/${encodeURIComponent(r.run_id)}`}>See earlier results</a>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
