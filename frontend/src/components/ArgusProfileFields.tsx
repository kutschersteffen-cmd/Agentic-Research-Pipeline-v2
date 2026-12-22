import { useEffect, useState } from "react";
import { MODES, OCR, PARSERS, READINGS, RERANKERS, SECTIONS, SEARCHES, modePatch } from "../lib/argusProfiles";
import type { ArgusProfileSettings, StepSettings } from "../types";

type Key = keyof ArgusProfileSettings;
type Patch = Partial<ArgusProfileSettings>;

/** The element ids, as step 3 had them before profiles (`argus-mode`, `argus-evidence`). */
const IDS: Record<Key, string> = {
  mode: "mode", passages_per_field: "evidence", batch_size: "group", send_below_score: "score", model: "model", ocr: "ocr", cost_limit_usd: "cost",
  parser: "parser", search: "search", reranker: "reranker", rerank_candidates: "rerank-top", verifier_model: "verifier", adjudicator_model: "adjudicator",
  reading: "reading", pages_per_field: "pages",
};

/** The options of a select whose key may be left to the app's own setting (`null`). */
export function ChoiceOptions({ list, appSetting }: { list: readonly (readonly [string, string])[]; appSetting: boolean }) {
  return <>{appSetting && <option value="">App setting</option>}{list.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</>;
}

/** A number that is typed freely and taken when it is a whole or decimal value inside the range. */
function NumberField({ id, label, hint, value, min, max, step, disabled, onChange, onBlur }: {
  id: string; label: string; hint: string; value: number; min: number; max: number; step: number; disabled?: boolean;
  onChange: (n: number) => void; onBlur?: () => void;
}) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  return (
    <label className="field-label">
      {label}
      <input
        id={id} type="number" min={min} max={max} step={step} value={text} disabled={disabled} aria-describedby={`${id}-hint`}
        onChange={(e) => {
          setText(e.target.value);
          const n = Number(e.target.value);
          if (e.target.value.trim() !== "" && Number.isFinite(n) && n >= min && n <= max) onChange(n);
        }}
        onBlur={() => {
          setText(String(value)); // a value outside the range is dropped
          onBlur?.();
        }}
      />
      <span id={`${id}-hint`} className="muted">{hint}</span>
    </label>
  );
}

const LLM_MODEL_OPTIONS = [
  "gemini-3.8-flash",
  "gemini-4-argon",
  "gemini-2.5-pro",
  "gemini-2.5-flash",
  "claude-sonnet-5-5",
  "claude-opus-5-5",
  "claude-haiku-4.5",
] as const;

/** A model name picked from Gemini/Claude presets or typed freely; empty is `null`, the quality's own choice. */
function ModelField({ id, label, hint, value, disabled, onChange, onBlur }: {
  id: string; label: string; hint: string; value: string | null; disabled?: boolean; onChange: (v: string | null) => void; onBlur?: () => void;
}) {
  return (
    <label className="field-label">
      {label}
      <input id={id} type="text" list="arp-llm-models" value={value ?? ""} placeholder="as the quality sets it" disabled={disabled}
        onChange={(e) => onChange(e.target.value.trim() || null)} onBlur={onBlur} />
      <span className="muted">{hint}</span>
    </label>
  );
}

/** A whole number that may be left empty (`null`, the app's setting). */
function OptionalNumber({ id, label, hint, value, min, max, disabled, onChange, onBlur }: {
  id: string; label: string; hint: string; value: number | null; min: number; max: number; disabled?: boolean; onChange: (n: number | null) => void; onBlur?: () => void;
}) {
  const [text, setText] = useState(value === null ? "" : String(value));
  useEffect(() => setText(value === null ? "" : String(value)), [value]);
  return (
    <label className="field-label">
      {label}
      <input
        id={id} type="number" min={min} max={max} step={1} value={text} placeholder="app setting" disabled={disabled}
        onChange={(e) => {
          setText(e.target.value);
          const n = Number(e.target.value);
          if (e.target.value.trim() === "") onChange(null);
          else if (Number.isInteger(n) && n >= min && n <= max) onChange(n);
        }}
        onBlur={() => { setText(value === null ? "" : String(value)); onBlur?.(); }}
      />
      <span className="muted">{hint}</span>
    </label>
  );
}

/** The settings of one profile as form rows. `onChange` takes each change at once (`now`: a choice, to be saved right away);
 * `onCommit` is a typed field left. `base` is the profile a run's overrides sit on (step 3): a key the profile has set can
 * only be changed to another value there, so "App setting" is offered for the keys whose profile value is `null`. */
export function ArgusProfileFields({ value, onChange, onCommit, disabled, prefix, keys, modes = null, base }: {
  modes?: Record<string, StepSettings> | null; value: ArgusProfileSettings; onChange: (patch: Patch, now?: boolean) => void; onCommit?: () => void; disabled?: boolean; prefix: string; keys?: Key[];
  base?: ArgusProfileSettings;
}) {
  const id = (k: Key) => `${prefix}-${IDS[k]}`;
  const app = (k: Key) => !base || base[k] == null;
  const rows: Record<Key, React.ReactNode> = {
    parser: (
      <label className="field-label" key="parser">
        PDF reader
        <select id={id("parser")} value={value.parser ?? ""} disabled={disabled} onChange={(e) => onChange({ parser: (e.target.value || null) as ArgusProfileSettings["parser"] }, true)}>
          <ChoiceOptions list={PARSERS} appSetting={app("parser")} />
        </select>
        <span className="muted">How a PDF is read. Docling is the most accurate on tables; Text only is the fastest and reads no tables or scans.</span>
      </label>
    ),
    search: (
      <label className="field-label" key="search">
        Search
        <select id={id("search")} value={value.search ?? ""} disabled={disabled} onChange={(e) => onChange({ search: (e.target.value || null) as ArgusProfileSettings["search"] }, true)}>
          <ChoiceOptions list={SEARCHES} appSetting={app("search")} />
        </select>
        <span className="muted">Whether passages are found by their words only or by words and meaning.</span>
      </label>
    ),
    reranker: (
      <label className="field-label" key="reranker">
        Reranker
        <select id={id("reranker")} value={value.reranker ?? ""} disabled={disabled} onChange={(e) => onChange({ reranker: (e.target.value || null) as ArgusProfileSettings["reranker"] }, true)}>
          <ChoiceOptions list={RERANKERS} appSetting={app("reranker")} />
        </select>
        <span className="muted">Orders the found passages again, more precisely and more slowly. Needs search by words and meaning.</span>
      </label>
    ),
    rerank_candidates: <OptionalNumber key="rc" id={id("rerank_candidates")} label="Passages the reranker sees" hint="Passages handed to the reranker, 5 to 200." value={value.rerank_candidates} min={5} max={200} disabled={disabled}
      onChange={(n) => onChange({ rerank_candidates: n })} onBlur={onCommit} />,
    verifier_model: <ModelField key="vm" id={id("verifier_model")} label="Verifier model" hint="Must differ from the extractor model. Leave empty to use the model the quality picks." value={value.verifier_model} disabled={disabled}
      onChange={(v) => onChange({ verifier_model: v })} onBlur={onCommit} />,
    adjudicator_model: <ModelField key="am" id={id("adjudicator_model")} label="Adjudicator model" hint="Settles a value the extractor and the verifier disagree on. Leave empty to use the model the quality picks." value={value.adjudicator_model} disabled={disabled}
      onChange={(v) => onChange({ adjudicator_model: v })} onBlur={onCommit} />,
    mode: (
      <label className="field-label" key="mode">
        Quality
        <select id={id("mode")} value={value.mode} disabled={disabled} onChange={(e) => { onChange(modePatch(e.target.value as ArgusProfileSettings["mode"], modes), true); }}>
          {MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <span className="muted">Picks the models and how much is checked, and fills the evidence count, fields per call and review score for it. Cheap is fastest, Max is most thorough.</span>
      </label>
    ),
    model: (
      <label className="field-label" key="model">
        Extractor model
        <input id={id("model")} type="text" list="arp-llm-models" value={value.model ?? ""} placeholder="as the quality sets it" disabled={disabled}
          onChange={(e) => onChange({ model: e.target.value.trim() ? e.target.value : null })} onBlur={onCommit} />
        <span className="muted">Pick a Gemini or Claude model, or leave empty to use the model the quality picks.</span>
      </label>
    ),
    passages_per_field: <NumberField key="p" id={id("passages_per_field")} label="Evidence passages" hint="Passages each field's extractor sees, 1 to 50." value={value.passages_per_field} min={1} max={50} step={1} disabled={disabled}
      onChange={(n) => onChange({ passages_per_field: n })} onBlur={onCommit} />,
    reading: (
      <label className="field-label" key="reading">
        What the model reads
        <select id={id("reading")} value={value.reading ?? ""} disabled={disabled} onChange={(e) => onChange({ reading: (e.target.value || null) as ArgusProfileSettings["reading"] }, true)}>
          <ChoiceOptions list={READINGS} appSetting={app("reading")} />
        </select>
        <span className="muted">The best passages of a report, or the whole pages they stand on, as text and image. Whole pages cost more.</span>
      </label>
    ),
    pages_per_field: <OptionalNumber key="pp" id={id("pages_per_field")} label="Pages per field" hint="Pages each field's extractor sees when it reads whole pages, 1 to 20." value={value.pages_per_field} min={1} max={20} disabled={disabled}
      onChange={(n) => onChange({ pages_per_field: n })} onBlur={onCommit} />,
    batch_size: <NumberField key="b" id={id("batch_size")} label="Fields per call" hint="Fields extracted in one model call, 0 to 20; 0 or 1 is one call per field." value={value.batch_size} min={0} max={20} step={1} disabled={disabled}
      onChange={(n) => onChange({ batch_size: n })} onBlur={onCommit} />,
    send_below_score: <NumberField key="s" id={id("send_below_score")} label="Send to review below score" hint="A value under this score goes to the review queue, 0 to 1." value={value.send_below_score} min={0} max={1} step={0.05} disabled={disabled}
      onChange={(n) => onChange({ send_below_score: n })} onBlur={onCommit} />,
    ocr: (
      <label className="field-label" key="ocr">
        Read scanned pages (OCR)
        <select id={id("ocr")} value={value.ocr} disabled={disabled} onChange={(e) => { onChange({ ocr: e.target.value as ArgusProfileSettings["ocr"] }, true); }}>
          {OCR.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <span className="muted">Whether a value whose quote is not in the text is read off the page image.</span>
      </label>
    ),
    cost_limit_usd: <NumberField key="c" id={id("cost_limit_usd")} label="Stop a run at (USD)" hint="No new company starts once a run has cost this much; those running finish." value={value.cost_limit_usd} min={0.01} max={100000} step={1} disabled={disabled}
      onChange={(n) => onChange({ cost_limit_usd: n })} onBlur={onCommit} />,
  };
  return (
    <>
      <datalist id="arp-llm-models">
        {LLM_MODEL_OPTIONS.map((m) => <option key={m} value={m} />)}
      </datalist>
      {(keys ?? SECTIONS.flatMap((s) => s.keys)).map((k) => rows[k])}
    </>
  );
}
