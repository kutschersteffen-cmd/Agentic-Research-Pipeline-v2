import { useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";
import { errorDetail } from "../../lib/barrier";
import { NO_OVERRIDES, OCR, ON_OFF, OPEN_ONLY, PARSERS, READINGS, READ_TOGETHER, RERANKERS, SEARCHES, effectiveSettings, modePatch, nextOverrides, pickedProfile, sameOverrides } from "../../lib/argusProfiles";
import { useAppSettings } from "../../lib/appSettings";
import { useConfirm } from "../../lib/useConfirm";
import type { ArgusFlow as Flow, ArgusProfile, ArgusProfileOverrides, ArgusProfileSettings, ArgusProfileTemplate, StepSettings } from "../../types";
import { WorkButton } from "../WorkButton";
import { MarkedRows } from "./markedRows";
import { Icon } from "../Icon";
import { Suggest } from "../ui/Combobox";

const PASSAGES = [1, 3, 5, 8, 10, 15, 20, 30, 50];
const PAGES = [1, 3, 6, 8, 10, 15, 20];
const CANDIDATES = [10, 20, 30, 50, 100, 200];
const FIELDS_PER_CALL = [0, 3, 5, 10, 15, 20];
const CHECKED_FIELDS_PER_CALL = [10, 20, 30, 40];
const QUOTE_MATCH = [0.8, 0.85, 0.9, 0.92, 0.95, 1];
const SCORES = [0.5, 0.6, 0.7, 0.8, 0.9];
const COSTS = [1, 5, 10, 25, 50, 100, 250, 1000];

const LLM_MODEL_OPTIONS = [
  "gemini-3.8-flash",
  "gemini-helium",
  "gemini-4-carbon",
  "gemini-2.5-pro",
  "gemini-2.5-flash",
  "claude-sonnet-5-5",
  "claude-opus-5-5",
  "claude-haiku-4.5",
] as const;

/** The options of a select whose key may be left empty (`null`): the first one then names what the app uses, and that value is not
 * listed twice unless it is the one chosen. */
function ChoiceOptions({ list, appSetting, app, value }: { list: readonly (readonly [string, string])[]; appSetting: boolean; app?: string | null; value?: string | null }) {
  const own = appSetting ? list.find(([v]) => v === app) : undefined;
  return <>{appSetting && <option value="">{own ? `${own[1]} (default)` : "Default"}</option>}{list.filter((x) => x !== own || value === x[0]).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</>;
}

/** On or off; `open` adds a third choice, a second model that only reads the values still open. */
function OnOff<V extends boolean | "open">({ id, value, appSetting, app, open = false, busy, onChange }: { id: string; value: V | null; appSetting: boolean; app?: V | null; open?: boolean; busy: boolean; onChange: (v: V | null) => void }) {
  const word = (v: V | null | undefined) => (v == null ? "" : v === "open" ? "open" : v ? "on" : "off");
  const read = (w: string) => (w === "" ? null : w === "open" ? "open" : w === "on") as V | null;
  return (
    <select id={id} value={word(value)} disabled={busy} onChange={(e) => onChange(read(e.target.value))}>
      <ChoiceOptions list={open ? [...ON_OFF, OPEN_ONLY] : ON_OFF} appSetting={appSetting} app={word(app)} value={word(value)} />
    </select>
  );
}

/** The numbers a select offers, with the one the run has now when it is not among them. */
const withCurrent = (list: number[], now: number | null | undefined) => (now == null || list.includes(now) ? list : [...list, now].sort((a, b) => a - b));

function Row({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  const marked = useContext(MarkedRows);
  return (
    <div className="flow-set-row" data-marked={marked.ids.has(id) || undefined}>
      <label htmlFor={id}>{label}{marked.ids.has(id) && <span className="flow-set-mark">{marked.text}</span>}</label>
      {children}
    </div>
  );
}

/** A model name picked from the list or typed freely, saved when the field is left; empty is the quality's own model. */
function ModelInput({ id, label, value, app, disabled, onSave }: { id: string; label: string; value: string | null; app?: string; disabled: boolean; onSave: (v: string | null) => void }) {
  const [text, setText] = useState(value ?? "");
  const [saved, setSaved] = useState(value);
  if (value !== saved) { // not in an effect: one that runs late would undo what was just typed
    setSaved(value);
    setText(value ?? "");
  }
  const save = () => (text.trim() || null) !== value && onSave(text.trim() || null);
  return (
    <Row id={id} label={label}>
      <Suggest id={id} maxLength={120} options={LLM_MODEL_OPTIONS} value={text} placeholder={app ? `${app} (default)` : "Default"} disabled={disabled} onChange={setText} onLeave={save} />
    </Row>
  );
}

/** What the reader for tables in pictures does, or that this machine has no graphics card for it. */
function PictureTablesNote() {
  const here = useQuery({ queryKey: ["argus", "picture-tables"], queryFn: async () => unwrap(await typedApi.GET("/api/argus/profiles/picture-tables")), staleTime: 300_000 }).data;
  return (
    <p className="muted flow-set-note">
      {here?.available === false
        ? "Tables in pictures cannot be read here: no usable graphics card or model files. The run goes on with Docling alone."
        : "Tables that are only a picture are also read, on the graphics card. Charts are not."}
    </p>
  );
}

/** Every setting of an extraction profile that is not its name: what is read, how and what is checked. `now` is what counts, `own` says
 * whether the chosen template sets a key itself (then "Default" is no choice), `speed` stands with the extraction settings. */
export function ProfileFields({ now, own, modes, busy, change, speed, costNote }: {
  now: ArgusProfileSettings; own: (key: keyof ArgusProfileSettings) => boolean; modes: Record<string, StepSettings> | null; busy: boolean;
  change: (patch: Partial<ArgusProfileSettings>) => void; speed?: ReactNode; costNote?: string;
}) {
  const appSettings = useAppSettings(now);
  const number = (v: string) => (v === "" ? null : Number(v));
  const app = (key: keyof ArgusProfileSettings) => !own(key);
  return (
    <>
      <Row id="fs-mode" label="Mode">
        <select id="fs-mode" value={now.mode} disabled={busy} onChange={(e) => change(modePatch(e.target.value as typeof now.mode, modes))}>
          <option value="cheap">cheap</option>
          <option value="normal">normal</option>
          <option value="max">max</option>
        </select>
      </Row>
      <Row id="fs-cost" label="Cost limit (USD)">
        <select id="fs-cost" value={now.cost_limit_usd} disabled={busy} onChange={(e) => change({ cost_limit_usd: Number(e.target.value) })}>
          {withCurrent(COSTS, now.cost_limit_usd).map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </Row>
      {costNote && <p className="muted flow-set-note">{costNote}</p>}

      <h3>Documents</h3>
      <Row id="fs-parser" label="PDF reader">
        <select id="fs-parser" value={now.parser ?? ""} disabled={busy} onChange={(e) => change({ parser: (e.target.value || null) as typeof now.parser })}>
          <ChoiceOptions list={PARSERS} appSetting={app("parser")} app={appSettings.parser} value={now.parser} />
        </select>
      </Row>
      {now.parser === "docling_pictures" && <PictureTablesNote />}

      <Row id="fs-ocr" label="Read scanned pages (OCR)">
        <select id="fs-ocr" value={now.ocr} disabled={busy} onChange={(e) => change({ ocr: e.target.value as typeof now.ocr })}>
          {OCR.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </Row>
      <ModelInput id="fs-vision" label="Page image model" value={now.vision_model} app={appSettings.vision_model} disabled={busy} onSave={(vision_model) => change({ vision_model })} />
      <Row id="fs-tagged" label="Tagged SEC values first">
        <OnOff id="fs-tagged" value={now.tagged_first} appSetting={app("tagged_first")} app={appSettings.tagged_first} busy={busy} onChange={(tagged_first) => change({ tagged_first })} />
      </Row>

      <h3>Extraction</h3>
      <ModelInput id="fs-model" label="Extractor model" value={now.model} app={appSettings.model} disabled={busy} onSave={(model) => change({ model })} />
      <Row id="fs-search" label="Search">
        <select id="fs-search" value={now.search ?? ""} disabled={busy} onChange={(e) => change({ search: (e.target.value || null) as typeof now.search })}>
          <ChoiceOptions list={SEARCHES} appSetting={app("search")} app={appSettings.search} value={now.search} />
        </select>
      </Row>
      <Row id="fs-reading" label="What the model reads">
        <select id="fs-reading" value={now.reading ?? ""} disabled={busy} onChange={(e) => change({ reading: (e.target.value || null) as typeof now.reading })}>
          <ChoiceOptions list={READINGS} appSetting={app("reading")} app={appSettings.reading} value={now.reading} />
        </select>
      </Row>
      <Row id="fs-pages" label="Pages per field">
        <select id="fs-pages" value={now.pages_per_field ?? ""} disabled={busy} onChange={(e) => change({ pages_per_field: number(e.target.value) })}>
          {app("pages_per_field") && <option value="">{appSettings.pages_per_field ? `${appSettings.pages_per_field} (default)` : "Default"}</option>}
          {withCurrent(PAGES, now.pages_per_field).filter((n) => !app("pages_per_field") || n !== appSettings.pages_per_field || n === now.pages_per_field).map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </Row>
      <Row id="fs-passages" label="Passages per field">
        <select id="fs-passages" value={now.passages_per_field} disabled={busy} onChange={(e) => change({ passages_per_field: Number(e.target.value) })}>
          {withCurrent(PASSAGES, now.passages_per_field).map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </Row>
      {(now.reading ?? appSettings.reading) === "checked" ? (
        <>
          <Row id="fs-together" label="Fields read together">
            <select id="fs-together" value={now.read_together ?? ""} disabled={busy} onChange={(e) => change({ read_together: (e.target.value || null) as typeof now.read_together })}>
              <ChoiceOptions list={READ_TOGETHER} appSetting={app("read_together")} app={appSettings.read_together} value={now.read_together} />
            </select>
          </Row>
          {(now.read_together ?? appSettings.read_together) !== "single" && (
            <Row id="fs-percall" label="Fields per call, at most">
              <select id="fs-percall" value={now.fields_per_call ?? ""} disabled={busy} onChange={(e) => change({ fields_per_call: number(e.target.value) })}>
                {app("fields_per_call") && <option value="">{appSettings.fields_per_call ? `${appSettings.fields_per_call} (default)` : "Default"}</option>}
                {withCurrent(CHECKED_FIELDS_PER_CALL, now.fields_per_call).filter((n) => !app("fields_per_call") || n !== appSettings.fields_per_call || n === now.fields_per_call).map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </Row>
          )}
          <Row id="fs-again" label="Ask again when unsure">
            <OnOff id="fs-again" value={now.ask_again} appSetting={app("ask_again")} app={appSettings.ask_again} busy={busy} onChange={(ask_again) => change({ ask_again })} />
          </Row>
        </>
      ) : (
        <Row id="fs-group" label="Fields per call">
          <select id="fs-group" value={now.batch_size} disabled={busy} onChange={(e) => change({ batch_size: Number(e.target.value) })}>
            {withCurrent(FIELDS_PER_CALL, now.batch_size).map((n) => <option key={n} value={n}>{n || "One call per field"}</option>)}
          </select>
        </Row>
      )}
      {speed}

      <h3>Verification</h3>
      <Row id="fs-second" label="Second model checks">
        <OnOff id="fs-second" value={now.second_model} appSetting={app("second_model")} app={appSettings.second_model} open={(now.reading ?? appSettings.reading) === "checked" || now.second_model === "open"} busy={busy} onChange={(second_model) => change({ second_model })} />
      </Row>
      {now.second_model == null && (now.reading ?? appSettings.reading) === "checked" && (
        <p className="muted flow-set-note">Lists in a schema are still read by two models.</p>
      )}
      <Row id="fs-critical" label="Critical review">
        <OnOff id="fs-critical" value={now.critical_review} appSetting={app("critical_review")} app={appSettings.critical_review} busy={busy} onChange={(critical_review) => change({ critical_review })} />
      </Row>
      {(now.critical_review ?? appSettings.critical_review) && (
        <p className="muted flow-set-note">After the code checks, the verifier model looks at all values of a company at once, with the full text of its reports. A value it shows to be wrong waits for a person. About 0.22 USD per report, measured with gemini-helium.</p>
      )}
      {((now.second_model ?? appSettings.second_model) !== false || (now.critical_review ?? appSettings.critical_review)) && (
        <>
          <ModelInput id="fs-verifier" label="Verifier model" value={now.verifier_model} app={appSettings.verifier_model} disabled={busy} onSave={(verifier_model) => change({ verifier_model })} />
          {(now.second_model ?? appSettings.second_model) !== "open" && (now.second_model ?? appSettings.second_model) !== false && <ModelInput id="fs-adjudicator" label="Adjudicator model" value={now.adjudicator_model} app={appSettings.adjudicator_model} disabled={busy} onSave={(adjudicator_model) => change({ adjudicator_model })} />}
        </>
      )}
      <Row id="fs-quote" label="Quote match, at least">
        <select id="fs-quote" value={now.quote_match ?? ""} disabled={busy} onChange={(e) => change({ quote_match: number(e.target.value) })}>
          {app("quote_match") && <option value="">{appSettings.quote_match ? `${appSettings.quote_match} (default)` : "Default"}</option>}
          {withCurrent(QUOTE_MATCH, now.quote_match).filter((n) => !app("quote_match") || n !== appSettings.quote_match || n === now.quote_match).map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </Row>
      <Row id="fs-score" label="Send to review below score">
        <select id="fs-score" value={now.send_below_score} disabled={busy} onChange={(e) => change({ send_below_score: Number(e.target.value) })}>
          {withCurrent(SCORES, now.send_below_score).map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </Row>
      <Row id="fs-reranker" label="Reranker">
        <select id="fs-reranker" value={now.reranker ?? ""} disabled={busy} onChange={(e) => change({ reranker: (e.target.value || null) as typeof now.reranker })}>
          <ChoiceOptions list={RERANKERS} appSetting={app("reranker")} app={appSettings.reranker} value={now.reranker} />
        </select>
      </Row>
      <Row id="fs-candidates" label="Passages the reranker sees">
        <select id="fs-candidates" value={now.rerank_candidates ?? ""} disabled={busy} onChange={(e) => change({ rerank_candidates: number(e.target.value) })}>
          {app("rerank_candidates") && <option value="">{appSettings.rerank_candidates ? `${appSettings.rerank_candidates} (default)` : "Default"}</option>}
          {withCurrent(CANDIDATES, now.rerank_candidates).filter((n) => !app("rerank_candidates") || n !== appSettings.rerank_candidates || n === now.rerank_candidates).map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </Row>
    </>
  );
}

/** Keeps the settings as they stand under a name, makes the chosen template the default or deletes it. The name is asked in place of
 * the buttons, so nothing moves. `onChanged` gets the template the extraction uses from now on: null is the default one, nothing keeps it. */
export function TemplateActions({ picked, taken, settings, busy, onChanged, saveOnly, replaceNote = "A template has this name. Replace changes it for everyone." }: {
  picked: ArgusProfile; taken: string[]; settings: ArgusProfileSettings; busy: boolean; onChanged: (use?: string | null) => Promise<void>;
  /** Without "Make default" and "Delete", which a theme leaves to Argus. */
  saveOnly?: boolean; replaceNote?: string;
}) {
  const [canEdit, setCanEdit] = useState(false);
  const [name, setName] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    api.getMe().then((m) => setCanEdit(m.role !== "viewer"), () => undefined);
  }, []);
  const off = busy || working || !canEdit;
  const clean = name?.trim() ?? "";
  const run = async (write: () => Promise<unknown>, use?: string | null) => {
    setWorking(true);
    setError("");
    try {
      await write();
      await onChanged(use);
      setName(null);
    } catch (e) {
      setError(errorDetail(e as Error));
    } finally {
      setWorking(false);
    }
  };
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (clean) void run(() => (taken.includes(clean) ? api.updateArgusProfile(clean, settings) : api.createArgusProfile(clean, settings)), clean);
  };
  const { ask, dialog } = useConfirm();
  const remove = () => {
    ask({ title: `Delete the template ${picked.name}?`, text: "Runs that used it keep their settings.", yes: "Delete", no: "Cancel" }, () => void run(() => api.deleteArgusProfile(picked.name), null));
  };
  return (
    <div className="flow-set-actions">
      {dialog}
      {name === null ? (
        <>
          <button type="button" className="secondary" disabled={off} onClick={() => setName("")}><Icon name="Save" />Save as template</button>
          {!saveOnly && <WorkButton className="secondary" disabled={off || picked.default} onClick={() => run(() => api.makeArgusProfileDefault(picked.name))}>Make default</WorkButton>}
          {!saveOnly && <button type="button" className="secondary" disabled={off || picked.default} aria-busy={working} title={picked.default ? "Make another template the default first." : undefined} onClick={remove}><Icon name="Remove" />Delete</button>}
        </>
      ) : (
        <form aria-label="Save as template" onSubmit={save} onKeyDown={(e) => e.key === "Escape" && setName(null)}>
          <input aria-label="Name of the template" autoFocus required maxLength={60} placeholder="Name of the template" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="submit" disabled={off || !clean} aria-busy={working}>{taken.includes(clean) ? "Replace" : "Save"}</button>
          <button type="button" className="secondary" onClick={() => setName(null)}>Cancel</button>
          {taken.includes(clean) && <span className="muted" role="status">{replaceNote}</span>}
        </form>
      )}
      {error && <span className="error-text" role="alert">{error}</span>}
    </div>
  );
}

/** The Settings of an Argus flow, on its Profile step: every setting of the run in four groups, on top of a named template. A change is
 * saved on the flow at once and leaves the template as it is. */
export function FlowSetup({ flow, busy, act }: { flow: Flow; busy: boolean; act: (fn: () => Promise<Flow | void>) => void }) {
  const id = flow.flow_id;
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  const [modes, setModes] = useState<Record<string, StepSettings> | null>(null);
  const [starters, setStarters] = useState<ArgusProfileTemplate[]>([]); // ready-made ones for a CPU or a GPU machine, stored once chosen
  useEffect(() => {
    api.listArgusProfiles().then(setProfiles, () => undefined);
    api.listArgusProfileTemplates().then(setStarters, () => undefined);
    api.getExtractionPipeline("custom").then((p) => setModes(p.modes), () => undefined);
  }, []);
  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const overrides: ArgusProfileOverrides = flow.settings.overrides ?? NO_OVERRIDES;
  const now = picked ? effectiveSettings(picked.settings, overrides) : null;
  const save = (name: string, o: ArgusProfileOverrides) => act(() => api.patchArgusFlow(id, { settings: { ...flow.settings, profile: name, overrides: o } }));
  const change = (patch: Partial<ArgusProfileSettings>) => {
    if (!picked) return;
    const next = nextOverrides(picked.settings, overrides, patch);
    if (flow.settings.profile !== picked.name || !sameOverrides(overrides, next)) save(picked.name, next);
  };
  const pick = (name: string) => {
    const starter = starters.find((t) => t.name === name);
    if (!starter || profiles!.some((p) => p.name === name)) return save(name, NO_OVERRIDES);
    act(async () => {
      const made = await api.createArgusProfile(name, starter.settings);
      setProfiles((list) => [...(list ?? []), made]);
      return api.patchArgusFlow(id, { settings: { ...flow.settings, profile: name, overrides: NO_OVERRIDES } });
    });
  };
  const changed = async (use?: string | null) => {
    const list = await api.listArgusProfiles();
    setProfiles(list);
    if (use !== undefined) save(use ?? pickedProfile(list, null)!.name, NO_OVERRIDES);
  };
  const own = (key: keyof ArgusProfileSettings) => picked?.settings[key] != null;

  return (
    <div className="flow-setup">
      {!picked || !now ? (
        <p className={profiles === null ? "muted loading" : "muted"} role="status">{profiles === null ? "Loading the settings…" : "No settings template found."}</p>
      ) : (
        <>
          <h3>Scope</h3>
          <Row id="fs-profile" label="Settings template">
            <select id="fs-profile" value={picked.name} disabled={busy} onChange={(e) => pick(e.target.value)}>
              {profiles!.map((p) => <option key={p.name} value={p.name}>{p.default ? `${p.name} (default)` : p.name}</option>)}
              {starters.filter((t) => !profiles!.some((p) => p.name === t.name)).map((t) => <option key={t.name} value={t.name}>{t.name}</option>)}
            </select>
          </Row>
          <ProfileFields now={now} own={own} modes={modes} busy={busy} change={change} speed={
          <Row id="fs-batch" label="Speed">
            <select id="fs-batch" value={flow.settings.batch ? "batch" : "live"} disabled={busy} onChange={(e) => act(() => api.patchArgusFlow(id, { settings: { ...flow.settings, batch: e.target.value === "batch" } }))}>
              <option value="live">Live</option>
              <option value="batch">Batch (50% cheaper, slower)</option>
            </select>
          </Row>
          } />

          <TemplateActions key={picked.name} picked={picked} taken={profiles!.map((p) => p.name)} settings={now} busy={busy} onChanged={changed} />
        </>
      )}
    </div>
  );
}
