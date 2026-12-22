import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { ruleMarkers, RulesList } from "../components/RulesList";
import { FlowSetup } from "../components/argus/FlowSetup";
import { SchemaAsk } from "../components/argus/SchemaAsk";
import { SchemaFieldsEditor } from "../components/SchemaFieldsEditor";
import { errorDetail } from "../lib/barrier";
import { NO_OVERRIDES, pickedProfile } from "../lib/argusProfiles";
import { ruleInputs, sameRule } from "../lib/ruleSentence";
import { bumpChangedFields, newDocsLine, newFieldId, newSchemaId, newestVersions, presetCountText, releaseQuestion } from "../lib/argusFlow";
import type { ArgusFlow as Flow, ArgusProfile, ArgusProfileOverrides, DataPointSchema, FieldDefinition, RuleSuggestion } from "../types";

type SavedSchema = { schema_id: string; version: number; name: string; release_flag: boolean; field_count: number };
type Preset = { preset_id: string; name: string; field_count: number };
type Choice = NonNullable<Flow["schema_choice"]>;

const asChoice = (c: Partial<Choice> & Pick<Choice, "kind">): Choice => ({ schema_id: null, version: null, profile: null, pinned: false, ...c });

const blankField = (): FieldDefinition => ({
  field_id: newFieldId(), name: "", description: "", data_type: "number", unit: null, extraction_instructions: "", required: false,
  source_doc_types: [], seed_keywords: [],
});

/** The unsaved fields and the typed description of one flow, kept in this tab so a reload does not lose them. */
type StoredDraft = { editing: DataPointSchema; words: string };
const draftKey = (flowId: string) => `argus-draft:${flowId}`;
function storedDraft(flowId: string): StoredDraft | null {
  try {
    return JSON.parse(sessionStorage.getItem(draftKey(flowId)) ?? "null");
  } catch {
    return null; // storage blocked or not JSON: start without a draft
  }
}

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

/** The Profile step of an Argus flow: what to extract, its fields and the repeat warning. The settings are beside it. */
export function ArgusSchema({ flow, busy, act, onReleased }: { flow: Flow; busy: boolean; act: (fn: () => Promise<Flow | void>) => void; onReleased: (s: DataPointSchema) => void }) {
  const [saved, setSaved] = useState<SavedSchema[]>([]);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const id = flow.flow_id;
  const [stored] = useState(() => storedDraft(id));
  const [editing, setEditing] = useState<DataPointSchema | null>(stored?.editing ?? null); // unsaved fields: drafted, added or being edited
  // Rule suggestions for the unsaved fields: waiting ones block saving; dropped ones are not suggested again.
  const [waiting, setWaiting] = useState<RuleSuggestion[]>([]);
  const [dropped, setDropped] = useState<RuleSuggestion[]>([]);
  const [suggesting, setSuggesting] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [ruleError, setRuleError] = useState("");
  const latest = useRef(editing); // patches after an await apply to the fields as they are then
  latest.current = editing;
  const [words, setWords] = useState(stored?.words ?? "");
  useEffect(() => {
    try {
      if (editing) sessionStorage.setItem(draftKey(id), JSON.stringify({ editing, words } satisfies StoredDraft));
      else sessionStorage.removeItem(draftKey(id)); // saved, cancelled or replaced by another choice
    } catch {
      /* storage blocked or full: the draft then lives in the page only, as before */
    }
  }, [id, editing, words]);
  const [gone, setGone] = useState(false); // the chosen schema no longer exists
  const [role, setRole] = useState<string | null>(null);
  const [loadError, setLoadError] = useState("");
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null); // null: not loaded (or not readable)
  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const [indicatorCount, setIndicatorCount] = useState<number | null>(null);
  const choice = flow.schema_choice ?? null;

  useEffect(() => {
    api.listSchemas().then((s) => setSaved(newestVersions(s)), (e: Error) => setLoadError(errorDetail(e)));
    api.listPresets().then(setPresets, (e: Error) => setLoadError(errorDetail(e)));
    api.getMe().then((m) => setRole(m.role), () => setRole(null));
    api.listArgusProfiles().then(setProfiles, () => setProfiles(null));
    api.getTransitionPlanIndicators().then((i) => setIndicatorCount(i.length), () => setIndicatorCount(null));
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
    act(async () => {
      edit(null);
      return api.patchArgusFlow(id, { schema_choice: asChoice(c), repeat: {} });
    });
  const saveEditing = () =>
    act(async () => {
      if (!editing) return;
      const kept = { ...editing, fields: editing.fields.filter((f) => f.name.trim()) };
      const s = await api.registerSchema(bumpChangedFields(schema?.schema_id === editing.schema_id ? schema : null, kept));
      edit(null);
      setSaved(newestVersions(await api.listSchemas()));
      return api.patchArgusFlow(id, { schema_choice: asChoice({ kind: "schema", schema_id: s.schema_id, version: s.version ?? 1 }), repeat: {} });
    });
  const edit = (s: DataPointSchema | null) => {
    setEditing(s);
    setWaiting([]);
    setDropped([]);
    setRuleError("");
  };
  /** New suggestions replace the waiting ones, minus any matching an accepted rule or one dropped this session. */
  async function suggest(s: DataPointSchema) {
    setSuggesting(true);
    setRuleError("");
    try {
      const res = await api.suggestRules(s);
      const now = latest.current;
      if (now?.schema_id !== s.schema_id) return; // a new draft replaced the fields these rules name
      const known = [
        ...now.fields.flatMap((f) => (f.rules ?? []).map((rule) => ({ fieldId: f.field_id, rule }))),
        ...dropped.map((d) => ({ fieldId: d.field_id, rule: d.rule })),
      ];
      const helpers = res.helper_fields ?? [];
      setWaiting(
        (res.rules ?? [])
          .filter((r) => !known.some((k) => sameRule(k, { fieldId: r.field_id, rule: r.rule })))
          .map((r) => ({ ...r, helper_fields: helpers.filter((h) => h.field_id === r.field_id || ruleInputs(r.rule).includes(h.field_id)) })),
      );
    } catch (err) {
      setRuleError(`Rule suggestions failed: ${errorDetail(err as Error)}`);
    } finally {
      setSuggesting(false);
    }
  }
  /** A field marker's target: the field's first rule, else the first rule that reads it. */
  function showRules(fieldId: string) {
    const list = document.getElementById("argus-rules");
    const fid = CSS.escape(fieldId);
    const el = list?.querySelector<HTMLElement>(`[data-field="${fid}"]`) ?? list?.querySelector<HTMLElement>(`[data-reads~="${fid}"]`);
    el?.scrollIntoView({ block: "center" });
    el?.focus({ preventScroll: true });
  }

  const profileChoice = (name: string, o: ArgusProfileOverrides) => ({ ...flow.settings, profile: name, overrides: o });
  /** Picks a profile for this run, dropping the run's overrides (Ask ARP's Use button). */
  const pickProfile = (name: string) => {
    act(() => api.patchArgusFlow(id, { settings: profileChoice(name, NO_OVERRIDES) }));
  };
  /** Ask ARP's + Add: the fields join the unsaved draft, started from the shown schema or, with none, a new one named after
   *  the ask. A rule comes along only when every field it reads is in the draft, so Save never meets an unknown field. */
  const addAskedFields = (added: FieldDefinition[], asked: string) =>
    setEditing((now) => {
      const base = now ?? schema ?? { schema_id: newSchemaId(), name: asked.slice(0, 60) || "New schema", description: "", fields: [], created_at: new Date().toISOString(), version: 1, release_flag: false };
      const fields = [...base.fields, ...added.map((f) => ({ ...f, rules: [] }))];
      const ids = new Set(fields.map((f) => f.field_id));
      const rules = new Map(added.map((f) => [f.field_id, (f.rules ?? []).filter((r) => ruleInputs(r).every((i) => ids.has(i)))]));
      return { ...base, fields: fields.map((f) => (rules.has(f.field_id) ? { ...f, rules: rules.get(f.field_id) ?? [] } : f)) };
    });
  const shown = editing ?? schema;
  const keptBy = new Map<string, number>();
  // as the run counts them: kept files with a content key (every stored file has one)
  for (const f of flow.files) if (f.state === "kept" && f.content_key) keptBy.set(f.company_id, (keptBy.get(f.company_id) ?? 0) + 1);
  const same = flow.repeat_rows.filter((r) => r.kind === "same");
  const skipped = (cid: string) => flow.repeat[cid] === "skip" && same.some((r) => r.company_id === cid); // a stale Skip counts for nothing
  const companies = flow.companies.filter((c) => keptBy.has(c.company_id) && !skipped(c.company_id));
  const added = new Map(flow.repeat_rows.filter((r) => r.kind === "added").map((r) => [r.company_id, r.added]));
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
          <SchemaAsk flowId={id} profile={picked?.name ?? "Standard"} disabled={busy} have={(editing ?? schema)?.fields.map((f) => f.name) ?? []} onAddFields={addAskedFields} onUseProfile={pickProfile} />
          <div className="argus-schema-cols">
            <section className="card argus-schema-pick" aria-label="What to extract">
              <div className="argus-schema-way">
                <h2>Saved schemas</h2>
                {saved.length === 0 ? (
                  <p className="muted">None saved yet.</p>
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
                {choice?.kind === "schema" && choice.schema_id && (
                  <p><a href={`#/definitions/extraction/${encodeURIComponent(choice.schema_id)}`}>Edit in Definitions</a></p>
                )}
              </div>
              <div className="argus-schema-way">
                <h2>Templates</h2>
                <label className="field-label">
                  <span className="visually-hidden">Template</span>
                  <select
                    id="argus-template"
                    value=""
                    disabled={busy}
                    onChange={(e) => {
                      const [kind, key] = [e.target.value.slice(0, 1), e.target.value.slice(2)];
                      if (kind === "p")
                        act(async () => {
                          const s = await api.installPreset(key);
                          edit(null);
                          setSaved(newestVersions(await api.listSchemas()));
                          return api.patchArgusFlow(id, { schema_choice: asChoice({ kind: "schema", schema_id: s.schema_id, version: s.version }), repeat: {} });
                        });
                    }}
                  >
                    <option value="" disabled>Choose one…</option>
                    <optgroup label="Schema templates">
                      {presets.map((p) => <option key={p.preset_id} value={`p:${p.preset_id}`}>{p.name} · {presetCountText(p, indicatorCount)}</option>)}
                    </optgroup>
                  </select>
                </label>
              </div>
              <div className="argus-schema-way">
                <h2>Describe it in words</h2>
                <label className="field-label">
                  <span className="visually-hidden">What should be extracted?</span>
                  <textarea id="argus-describe" rows={2} value={words} onChange={(e) => setWords(e.target.value)} placeholder="e.g. green capex and its share of total capex" />
                </label>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy || suggesting || !words.trim()}
                  onClick={() =>
                    act(async () => {
                      setDrafting(true);
                      try {
                        const drafted = (await api.draftSchema(words)) as DataPointSchema;
                        edit(drafted);
                        latest.current = drafted;
                        void suggest(drafted);
                      } finally {
                        setDrafting(false);
                      }
                    })
                  }
                >
                  Draft fields
                </button>
                {drafting && <span className="muted" role="status"> Drafting fields…</span>}
              </div>
            </section>

            <section className="argus-schema-fields" aria-label="Fields">
              {!shown ? (
                <p className="muted">Choose a saved schema or a template, or describe what to extract.</p>
              ) : (
                <>
                  <h2>
                    {shown.name}
                    {!editing && schema && <span className="muted"> v{schema.version} · {schema.release_flag ? "released" : "draft"}</span>}
                    {editing && <span className="muted"> · not saved</span>}
                  </h2>
                  {editing ? (
                    <>
                      <SchemaFieldsEditor
                        fields={editing.fields}
                        onChange={(fields) => setEditing({ ...editing, fields })}
                        markers={ruleMarkers(editing, waiting)}
                        onMarkerClick={showRules}
                      />
                      <div id="argus-rules">
                        <RulesList
                          schema={editing}
                          waiting={waiting}
                          busy={busy || suggesting}
                          onSuggestAgain={() => suggest(editing)}
                          onChange={(n) => {
                            setEditing(n.schema);
                            setWaiting(n.waiting);
                            setDropped([...dropped, ...n.dropped]);
                          }}
                        />
                      </div>
                      {suggesting && <p className="muted" role="status">Suggesting rules…</p>}
                      {ruleError && <p className="error-text" role="alert">{ruleError}</p>}
                    </>
                  ) : (
                    <div className="table-wrap">
                      <table className="data-table stack-on-phone" aria-label="Fields to extract">
                        <thead>
                          <tr>
                            <th scope="col">Field</th>
                            <th scope="col">Type</th>
                            <th scope="col">Unit</th>
                            <th scope="col">What it means</th>
                            <th scope="col">Look in</th>
                          </tr>
                        </thead>
                        <tbody>
                          {shown.fields.map((f) => (
                            <tr key={f.field_id}>
                              <td data-label="Field">{f.name}</td>
                              <td data-label="Type" className="mono">{f.data_type}</td>
                              <td data-label="Unit">{f.unit || "—"}</td>
                              <td data-label="What it means">{f.description || "—"}</td>
                              <td data-label="Look in">{f.extraction_instructions ? <Clamped text={f.extraction_instructions} /> : "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  <div className="row-actions">
                    <button type="button" className="secondary" disabled={busy} onClick={() => setEditing({ ...(editing ?? shown), fields: [...(editing ?? shown).fields, blankField()] })}>
                      Add field
                    </button>
                    {editing ? (
                      <>
                        <button type="button" disabled={busy || suggesting || waiting.length > 0 || !editing.fields.some((f) => f.name.trim())} onClick={saveEditing}>
                          {waiting.length
                            ? `${waiting.length} rule ${waiting.length === 1 ? "suggestion" : "suggestions"} waiting`
                            : schema && editing.schema_id === schema.schema_id ? `Save as v${(schema.version ?? 0) + 1}` : "Save as a draft schema"}
                        </button>
                        <button type="button" className="link-button" onClick={() => edit(null)}>Cancel</button>
                      </>
                    ) : (
                      schema && (
                        <>
                          <button type="button" className="secondary" disabled={busy} onClick={() => edit(schema)}>
                            Edit as v{(schema.version ?? 0) + 1}
                          </button>
                          {!schema.release_flag && role === "approver" && (
                            <button type="button" className="secondary" disabled={busy} onClick={() => {
                              if (!window.confirm(releaseQuestion(schema.name, schema.version ?? 1, companies.length))) return;
                              act(async () => {
                                const released = await api.releaseSchema(schema.schema_id, schema.version ?? 1);
                                setSchema(released);
                                onReleased(released); // the Check step reads the schema too
                                setSaved(newestVersions(await api.listSchemas()));
                              });
                            }}>
                              Release
                            </button>
                          )}
                        </>
                      )
                    )}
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

      <section aria-label="Companies in this run" className="argus-run-list">
        <h2>Companies</h2>
        <ul>
          {flow.companies.filter((c) => keptBy.has(c.company_id)).map((c) => (
            <li key={c.company_id}>
              {c.name} · {keptBy.get(c.company_id)} {keptBy.get(c.company_id) === 1 ? "file" : "files"}
              {skipped(c.company_id) && <span className="muted"> · skipped</span>}
              {newDocsLine(added.get(c.company_id) ?? 0) && <span className="muted"> · {newDocsLine(added.get(c.company_id) ?? 0)}</span>}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
